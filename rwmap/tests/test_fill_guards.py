"""填充守卫回归：空笔刷不擦图、对象层不崩溃。"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from PySide6.QtWidgets import QApplication  # noqa: E402

from rwmap.document.layer import ObjectLayer, TileLayer  # noqa: E402
from rwmap.document.map_document import MapDocument  # noqa: E402


def _window():
    from rwmap.app.main_window import MainWindow
    app = QApplication.instance() or QApplication([])
    w = MainWindow(auto_open=False)
    tile = TileLayer(width=8, height=8, name="Ground",
                     cells=[1] * 64, readonly=False)
    objs = ObjectLayer(name="Objects")
    doc = MapDocument(width=8, height=8, tile_w=20, tile_h=20,
                      layers=[tile, objs], tilesets=[])
    w.state.doc = doc
    w.state.current_layer = tile
    w.state.profile.write_enabled = True
    w.state.brush_gid = 0
    w.state.stamp = None
    w.state.tool_id = "fill"
    w.scene.set_document(doc)
    w.view.set_document(doc)
    return w, tile, objs


class FillGuardTest(unittest.TestCase):
    def setUp(self):
        self.w, self.tile, self.objs = _window()

    def test_empty_brush_rejects_fill(self):
        with mock.patch.object(self.w, "_do_fill") as do:
            self.w._on_press(0, 0)
        do.assert_not_called()
        self.assertFalse(self.tile.dirty)
        self.assertEqual(self.w.state.undo_stack.count(), 0)

    def test_fill_with_brush_still_works(self):
        self.w.state.brush_gid = 9
        self.w._on_press(0, 0)
        self.assertEqual(set(self.tile.cells), {9})
        self.assertEqual(self.w.state.undo_stack.count(), 1)
        self.w.state.undo_stack.undo()
        self.assertEqual(set(self.tile.cells), {1})

    def test_object_layer_direct_fill_is_rejected(self):
        self.w.state.brush_gid = 9
        self.w._do_fill(self.objs, 0, 0)   # 不应抛 AttributeError
        self.assertEqual(set(self.tile.cells), {1})
        self.assertEqual(self.w.state.undo_stack.count(), 0)

    def test_none_layer_direct_fill_is_rejected(self):
        self.w.state.brush_gid = 9
        self.w._do_fill(None, 0, 0)
        self.assertEqual(self.w.state.undo_stack.count(), 0)

    def test_switching_to_fill_on_object_layer_is_rejected(self):
        self.w.state.current_layer = None
        self.w.state.tool_id = "brush"
        self.w._set_object_tool("fill")
        self.assertNotEqual(self.w.state.tool_id, "fill")


if __name__ == "__main__":
    unittest.main()
