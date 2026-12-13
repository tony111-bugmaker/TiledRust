"""独立「对象编辑」面板：无需打开节点图即可编辑选中对象。

内容直接复用节点图右侧的 :class:`TriggerInspector`（同一套类型 / 属性 /
连线 / 删除交互），数据来源仍是地图文档；面板只负责把画布选中对象翻译成
Inspector 需要的 GraphNode / edges，并把删除 / 连线操作转给节点图的命令实现。
"""
from __future__ import annotations

from PySide6.QtWidgets import QDockWidget

from ..document.map_object import object_uid
from .dock_chrome import install_title_bar
from .trigger_graph_dock import (
    EDGE_SPECS, GraphNode, _display_name, collect_graph,
)
from .trigger_inspector import TriggerInspector, EDGE_COLORS


class ObjectEditorDock(QDockWidget):
    """常驻停靠面板；显示画布当前选中的第一个对象的属性。"""

    def __init__(self, parent=None):
        super().__init__("对象编辑", parent)
        self.setObjectName("panels.object_editor")
        self.inspector = TriggerInspector(self)
        self.inspector.setMinimumWidth(260)
        self.setWidget(self.inspector)
        install_title_bar(self)
        self.doc = None
        self.undo_stack = None
        self.on_change = None
        self._uid = None
        self._oid = None
        self._updating = False
        self.inspector.objectDeleteRequested.connect(self._on_delete_object)
        self.inspector.edgeDeleteRequested.connect(self._on_delete_edge)
        self.inspector.edgeMenuRequested.connect(self._on_edge_menu)

    # ---------------- 外部 API ----------------
    def set_document(self, doc, undo_stack=None, on_change=None):
        """切换文档：清空旧对象并重新绑定撤销栈 / 刷新回调。"""
        self.doc = doc
        self.undo_stack = undo_stack
        self.on_change = on_change
        self._uid = self._oid = None
        self.inspector.set_context(doc, None, undo_stack, self._after_change)
        self.inspector.clear()

    def clear(self):
        self._uid = self._oid = None
        self.inspector.clear()

    def show_objects(self, objs):
        """画布选中变化：展示第一个对象（多选与节点图规则一致）。"""
        if self._updating:
            return
        if not objs:
            self.clear()
            return
        self.show_object(objs[0])

    def show_object(self, obj):
        if obj is None or self.doc is None:
            self.clear()
            return
        layer = self._layer_of(obj)
        if layer is None:
            self.clear()
            return
        data = collect_graph(self.doc)
        node = next((n for n in data.nodes.values()
                     if object_uid(n.obj) == object_uid(obj)), None)
        if node is None:
            # 不在节点图上（例如隐藏的波次触发器）：仍显示真实对象属性。
            node = GraphNode(
                f"@detail::{layer.name}::{obj.object_id}#{id(obj)}",
                obj, layer.name, str(obj.properties.get("id") or obj.object_id))
        edges = self._edges_for(data, node)
        self._uid, self._oid = object_uid(obj), getattr(obj, "object_id", None)
        self.inspector.set_context(self.doc, layer, self.undo_stack,
                                   self._after_change)
        self.inspector.set_merge_targets(
            list(getattr(node, "merge_members", ()) or (obj,)))
        self.inspector.show_node(node, edges, layer)

    def current_object(self):
        return self.inspector.obj if self.inspector is not None else None

    # ---------------- 内部 ----------------
    def _layer_of(self, obj):
        from ..document.layer import ObjectLayer
        uid = object_uid(obj)
        for layer in self.doc.layers:
            if not isinstance(layer, ObjectLayer):
                continue
            if any(o is obj or object_uid(o) == uid for o in layer.objects):
                return layer
        oid = getattr(obj, "object_id", None)
        return next((l for l in self.doc.layers
                     if isinstance(l, ObjectLayer)
                     and any(o.object_id == oid for o in l.objects)), None)

    @staticmethod
    def _edges_for(data, node):
        out = []
        for edge in data.edges:
            label, color, _direction = EDGE_SPECS[edge.kind]
            if edge.src == node.key:
                other = data.nodes.get(edge.dst)
                out.append(("out", label,
                            _display_name(other) if other else "?", color, edge))
            elif edge.dst == node.key:
                other = data.nodes.get(edge.src)
                out.append(("in", label,
                            _display_name(other) if other else "?", color, edge))
        return out

    def _graph_dock(self):
        window = self.window()
        return getattr(window, "trigger_graph_dock", None)

    def _fresh_edge(self, edge):
        """把面板的全文档图数据临时交给节点图命令实现，避免层过滤导致找不到端点。"""
        dock = self._graph_dock()
        if dock is None or edge is None:
            return dock, edge
        if dock.isHidden():
            # 节点图隐藏时它可能从未 refresh / 只显示某个层：直接给它一份
            # 面板刚用的全文档数据，保证端点可解析。可见时保留它自己的数据，
            # 避免覆盖正在渲染的图。
            dock.data = collect_graph(self.doc)
        fresh = next((e for e in dock.data.edges
                      if e.src == edge.src and e.dst == edge.dst
                      and e.kind == edge.kind), edge)
        return dock, fresh

    def _on_delete_object(self, obj):
        dock = self._graph_dock()
        if dock is not None:
            dock._delete_object(obj)

    def _on_delete_edge(self, edge):
        dock, edge = self._fresh_edge(edge)
        if dock is not None:
            dock.delete_edge(edge)

    def _on_edge_menu(self, edge, global_pos):
        dock, edge = self._fresh_edge(edge)
        if dock is not None:
            dock._show_edge_menu(edge, global_pos)

    def _after_change(self):
        """属性编辑写盘后刷新画布，并把面板重绑到同一逻辑对象。"""
        if self.on_change is not None:
            self.on_change()
        if self.doc is None or (self._uid is None and self._oid is None):
            return
        found = None
        from ..document.layer import ObjectLayer
        for layer in self.doc.layers:
            if not isinstance(layer, ObjectLayer):
                continue
            for obj in layer.objects:
                if ((self._uid is not None and object_uid(obj) == self._uid)
                        or (self._oid is not None
                            and obj.object_id == self._oid)):
                    found = obj
                    break
            if found is not None:
                break
        if found is not None:
            self._updating = True
            try:
                self.show_object(found)
            finally:
                self._updating = False
        else:
            self.clear()
