"""独立「对象编辑」面板回归：不打开节点图也能编辑选中对象。"""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from rwmap.app.main_window import MainWindow  # noqa: E402
from rwmap.document.layer import ObjectLayer  # noqa: E402
from rwmap.document.map_object import MapObject  # noqa: E402
from rwmap.rw.version import load_profile  # noqa: E402
from rwmap.utils.paths import as_path  # noqa: E402


class ObjectEditorDockTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.w = MainWindow(auto_open=False)

    def setUp(self):
        path = as_path(load_profile("1.15").sample_map)
        if not path.is_file():
            self.skipTest("缺少示例地图")
        self.w._open(path)
        self.doc = self.w.state.doc
        self.layer = next(l for l in self.doc.layers
                          if isinstance(l, ObjectLayer))
        self.obj = MapObject(object_id=99002, name="面板测试", type_="mapText",
                             shape="text", x=120, y=120, width=140, height=40,
                             text="面板文字")
        self.obj.properties.set("text", "面板文字")
        self.layer.objects.append(self.obj)
        self.w.scene.refresh_objects()

    # ---- 面板 ----
    def test_panel_registered_and_visible_without_graph(self):
        panel = self.w.object_editor_dock
        self.assertFalse(panel.isHidden())
        self.assertTrue(self.w.trigger_graph_dock.isHidden())
        self.assertEqual(panel.windowTitle(), "对象编辑")

    def test_select_object_shows_same_inspector(self):
        self.w.scene.set_selected_object(self.obj)
        panel = self.w.object_editor_dock
        self.assertIs(panel.inspector.obj, self.obj)
        self.assertIs(panel.inspector.layer, self.layer)
        self.assertIsNotNone(panel.inspector.f_name)
        self.assertEqual(panel.inspector.f_name.text(), "面板测试")

    def test_edge_rows_match_graph_data(self):
        source = MapObject(object_id=99003, name="来源", type_="mapText",
                           shape="rect", x=200, y=200, width=40, height=20)
        target = MapObject(object_id=99004, name="目标", type_="mapText",
                           shape="rect", x=300, y=200, width=40, height=20)
        source.properties.set("id", "src-panel")
        target.properties.set("id", "dst-panel")
        source.properties.set("alsoActivate", "dst-panel")
        self.layer.objects.extend([source, target])
        self.w.scene.refresh_objects()
        self.w.scene.set_selected_object(source)
        panel = self.w.object_editor_dock
        rows = [r for r in panel.inspector.edges if r[0] == "out"]
        self.assertTrue(rows)
        self.assertIn("目标", rows[0][2])
        self.assertEqual(rows[0][1], "激活")

    def test_panel_can_delete_edge_without_opening_graph(self):
        source = MapObject(object_id=99005, name="来源2", type_="mapText",
                           shape="rect", x=200, y=300, width=40, height=20)
        target = MapObject(object_id=99006, name="目标2", type_="mapText",
                           shape="rect", x=300, y=300, width=40, height=20)
        source.properties.set("id", "src2")
        target.properties.set("id", "dst2")
        source.properties.set("alsoActivate", "dst2")
        self.layer.objects.extend([source, target])
        self.w.scene.refresh_objects()
        self.w.scene.set_selected_object(source)
        rows = [r for r in self.w.object_editor_dock.inspector.edges
                if r[0] == "out" and r[1] == "激活"]
        self.assertTrue(rows)
        self.w.object_editor_dock.inspector.edgeDeleteRequested.emit(rows[0][4])
        self.assertNotIn("alsoActivate", source.properties.values)
        self.assertFalse(self.w.trigger_graph_dock.isHidden() is False
                         and self.w.trigger_graph_dock._dirty)

    def test_map_mode_switch_does_not_flash_ghost_window(self):
        """点地图模式下拉切换时，旧 vhint 不得无 parent 就 setVisible(True)。

        editingFinished 会写盘并重建面板；若 textEdited 在其后发出，会打到
        已脱父级的旧 QLabel，Qt 把它当顶层窗显示 → 截图里的幽灵空窗。
        """
        from PySide6.QtWidgets import QWidget
        from rwmap.widgets.trigger_inspector import ValueCombo

        info = next((o for o in self.layer.objects
                     if str(o.name).lower() == "map_info"), None)
        if info is None:
            self.skipTest("示例地图没有 map_info 对象")
        self.w.scene.set_selected_object(info)
        app = QApplication.instance()
        app.processEvents()
        rows = {k: e for k, e, _ in self.w.object_editor_dock.inspector._prop_rows}
        combo = rows.get("type")
        self.assertIsInstance(combo, ValueCombo)

        original = QWidget.setVisible
        offenders = []

        def guarded(widget, visible):
            if visible and widget.parent() is None:
                offenders.append(type(widget).__name__)
            return original(widget, visible)

        QWidget.setVisible = guarded
        try:
            combo.setCurrentIndex(combo.findData("survival"))
            app.processEvents()
        finally:
            QWidget.setVisible = original
        self.assertEqual(offenders, [], "切换地图模式弹出幽灵顶层窗")
        self.assertEqual(str(info.properties.get("type")), "survival")

    def test_clear_selection_clears_panel(self):
        self.w.scene.set_selected_object(self.obj)
        self.assertIsNotNone(self.w.object_editor_dock.inspector.obj)
        self.w.scene.set_selected_object(None)
        self.assertIsNone(self.w.object_editor_dock.inspector.obj)

    def test_inspector_edit_writes_doc_and_rebinds(self):
        self.w.scene.set_selected_object(self.obj)
        panel = self.w.object_editor_dock
        panel.inspector.f_name.setText("改名成功")
        panel.inspector.f_name.editingFinished.emit()
        current = next(o for o in self.layer.objects
                       if o.object_id == self.obj.object_id)
        self.assertEqual(current.name, "改名成功")
        self.assertIs(panel.inspector.obj, current)
        self.w.state.undo_stack.undo()
        self.assertEqual(
            next(o for o in self.layer.objects
                 if o.object_id == self.obj.object_id).name, "面板测试")


if __name__ == "__main__":
    unittest.main()
