"""回归：节点图连线绑定编号，改名不再断线、重名不再连错。

旧实现把引用写成触发器名字，改名后所有引用变悬空；`by_tid` / `by_name`
又是 setdefault，两个同名对象永远连到第一个。这里从「改名」「重名」「显示」
三个角度锁住新语义。
"""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtGui import QUndoStack  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from rwmap.document.layer import ObjectLayer  # noqa: E402
from rwmap.document.link_refs import (  # noqa: E402
    LINK_PROPS, ensure_unique_trigger_id, stable_ref,
)
from rwmap.document.map_document import MapDocument  # noqa: E402
from rwmap.document.map_object import MapObject, object_uid  # noqa: E402
from rwmap.document.properties import (  # noqa: E402
    PropertyBag, WAVE_GEN_TYPE, WAVE_MARK_PROPERTY, WAVE_NAME_PROPERTY,
    WAVE_NEXT_PROPERTY, WAVE_TIME_PROPERTY, WAVE_UNITS_PROPERTY,
)
from rwmap.widgets.trigger_graph_dock import (  # noqa: E402
    EDGE_SPECS, TriggerGraphDock, _display_name, collect_graph,
)


def _bag(**kwargs) -> PropertyBag:
    return PropertyBag(values={k: str(v) for k, v in kwargs.items()})


def _trig(oid, name, custom_id, **props):
    values = {"id": custom_id}
    values.update(props)
    return MapObject(object_id=oid, name=name, type_="unitDetect",
                     shape="point", x=oid * 20.0, y=0.0,
                     properties=_bag(**values), xml_element=object())


def _wave(oid, name, custom_id, next_ref=""):
    return MapObject(
        object_id=oid, name=name, type_=WAVE_GEN_TYPE, shape="point",
        x=oid * 20.0, y=0.0, visible=False,
        properties=_bag(
            id=custom_id, **{WAVE_MARK_PROPERTY: "1",
                             WAVE_NAME_PROPERTY: name,
                             WAVE_TIME_PROPERTY: "0:10",
                             WAVE_UNITS_PROPERTY: "1 bugMelee",
                             WAVE_NEXT_PROPERTY: next_ref}))


class LinkRefDataTest(unittest.TestCase):
    def test_link_props_match_edge_specs(self):
        self.assertEqual(set(LINK_PROPS), set(EDGE_SPECS))

    def test_stable_ref_uses_custom_id_and_fixes_duplicates(self):
        a = _trig(1, "甲", "7")
        b = _trig(1, "乙", "7")
        doc = MapDocument(layers=[ObjectLayer(name="Triggers", objects=[a, b])])
        ref_a = stable_ref(doc, a)
        ref_b = stable_ref(doc, b)
        self.assertNotEqual(ref_a, ref_b,
                            "重复编号必须重新分配，否则连线会连到第一个")
        self.assertNotEqual(a.properties.get("id"), b.properties.get("id"))
        self.assertEqual(stable_ref(doc, a), ref_a, "已唯一的编号应保持不变")

    def test_unique_id_keeps_existing_unique_id(self):
        a = _trig(1, "甲", "自定义")
        doc = MapDocument(layers=[ObjectLayer(name="Triggers", objects=[a])])
        self.assertEqual(ensure_unique_trigger_id(doc, a), "自定义")
        self.assertEqual(a.properties.get("id"), "自定义")


class RenameKeepsLinksTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def _dock(self, doc):
        from rwmap.widgets.trigger_graph_dock import TriggerGraphDock
        dock = TriggerGraphDock()
        dock.hide()
        dock.set_document(doc, QUndoStack(), None)
        dock._exit_overview()
        dock.refresh(fit=False)
        return dock

    def _rename_via_inspector(self, dock, name_edit):
        obj = next(o for o in dock.doc.layers[0].objects if o.name == name_edit)
        dock.select_objects([obj])
        inspector = dock.inspector
        inspector.f_name.setText("新名字")
        inspector.f_name.editingFinished.emit()
        dock.refresh(fit=False)

    def test_rename_migrates_name_based_also_activate(self):
        src = _trig(1, "源", "1", alsoActivate="旧名字")
        dst = _trig(2, "旧名字", "2")
        doc = MapDocument(layers=[ObjectLayer(name="Triggers", objects=[src, dst])])
        dock = self._dock(doc)
        before = collect_graph(doc)
        self.assertEqual(len(before.edges), 1)

        self._rename_via_inspector(dock, "旧名字")

        after = collect_graph(doc)
        self.assertEqual(len(after.edges), 1, "改名后连线不应断开")
        cur_src = next(o for o in doc.layers[0].objects if o.name == "源")
        self.assertEqual(cur_src.properties.get("alsoActivate"), "2",
                         "引用应从旧名字迁到目标的唯一编号")
        dst_key = next(n.key for n in after.nodes.values()
                       if n.obj.name == "新名字")
        self.assertEqual(after.edges[0].dst, dst_key)

    def test_rename_keeps_wave_chain(self):
        w1 = _wave(1, "第一波", "10", "第二波")
        w2 = _wave(2, "第二波", "11")
        doc = MapDocument(layers=[ObjectLayer(name="Triggers", objects=[w1, w2])])
        dock = self._dock(doc)
        self.assertEqual(len(collect_graph(doc).edges), 1)

        self._rename_via_inspector(dock, "第二波")

        data = collect_graph(doc)
        self.assertEqual(len(data.edges), 1, "波次链改名后不能断")
        first = next(o for o in doc.layers[0].objects if o.name == "第一波")
        self.assertEqual(first.properties.get(WAVE_NEXT_PROPERTY), "11")
        from rwmap.rw.wave_gen import validate_wave_chain
        self.assertEqual(validate_wave_chain(doc), [])

    def test_rename_from_triggers_dock_keeps_link(self):
        from rwmap.widgets.triggers_dock import TriggersDock
        src = _trig(1, "源", "1", alsoActivate="旧名字")
        dst = _trig(2, "旧名字", "2")
        doc = MapDocument(layers=[ObjectLayer(name="Triggers", objects=[src, dst])])
        panel = TriggersDock()
        panel.hide()
        panel.set_document(doc, QUndoStack(), None)
        panel._edit_field(doc.layers[0], doc.layers[0].objects[1],
                          "name", "新名字")

        data = collect_graph(doc)
        self.assertEqual(len(data.edges), 1)
        cur_src = next(o for o in doc.layers[0].objects if o.name == "源")
        self.assertEqual(cur_src.properties.get("alsoActivate"), "2")

    def test_undo_restores_old_name_and_reference(self):
        src = _trig(1, "源", "1", alsoActivate="旧名字")
        dst = _trig(2, "旧名字", "2")
        doc = MapDocument(layers=[ObjectLayer(name="Triggers", objects=[src, dst])])
        dock = self._dock(doc)
        self._rename_via_inspector(dock, "旧名字")
        self.assertEqual(collect_graph(doc).dangling, 0)
        dock.undo_stack.undo()
        objs = doc.layers[0].objects
        self.assertIn("旧名字", [o.name for o in objs])
        self.assertEqual(collect_graph(doc).edges[0].kind, "alsoActivate")


class DuplicateNameLinkTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_link_binds_second_duplicate_object_by_id(self):
        src = _trig(1, "源", "1")
        first = _trig(1, "attack_point", "10")
        second = _trig(1, "attack_point", "20")
        doc = MapDocument(layers=[ObjectLayer(
            name="Triggers", objects=[src, first, second])])
        uids = [object_uid(first), object_uid(second)]
        dock = TriggerGraphDock()
        dock.hide()
        dock.set_document(doc, QUndoStack(), None)
        dock._exit_overview()
        dock.refresh(fit=False)
        nodes = {object_uid(n.obj): n for n in dock.data.nodes.values()}
        owner = next(n for n in dock.data.nodes.values() if n.obj.name == "源")
        dock.create_link(owner, nodes[uids[1]])

        cur_src = next(o for o in doc.layers[0].objects if o.name == "源")
        self.assertIn("20", (cur_src.properties.get("alsoActivate") or ""))
        self.assertNotIn("attack_point", (cur_src.properties.get("alsoActivate") or ""))
        data = collect_graph(doc)
        self.assertEqual(len(data.edges), 1)
        target = next(n for n in data.nodes.values()
                      if object_uid(n.obj) == uids[1])
        self.assertEqual(data.edges[0].dst, target.key)

    def test_display_name_shows_name_and_id(self):
        obj = _trig(1, "attack_point", "20")
        doc = MapDocument(layers=[ObjectLayer(name="Triggers", objects=[obj])])
        node = next(iter(collect_graph(doc).nodes.values()))
        self.assertEqual(_display_name(node), "attack_point(20)")


if __name__ == "__main__":
    unittest.main()
