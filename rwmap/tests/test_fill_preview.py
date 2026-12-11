"""填充区域 hover 预览：延迟计算、缓存复用、上限与取消。"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import unittest  # noqa: E402

from PySide6.QtWidgets import QApplication  # noqa: E402

from rwmap.document.layer import TileLayer  # noqa: E402
from rwmap.document.map_document import MapDocument  # noqa: E402


def _window(w=8, h=8):
    from rwmap.app.main_window import MainWindow
    app = QApplication.instance() or QApplication([])
    win = MainWindow(auto_open=False)
    layer = TileLayer(width=w, height=h, name="Ground",
                      cells=[1] * (w * h), readonly=False)
    doc = MapDocument(width=w, height=h, tile_w=20, tile_h=20,
                      layers=[layer], tilesets=[])
    win.state.doc = doc
    win.state.current_layer = layer
    win.state.profile.write_enabled = True
    win.state.brush_gid = 9
    win.state.stamp = None
    win.state.tool_id = "fill"
    win.scene.set_document(doc)
    win.view.set_document(doc)
    return win, layer


class FillPreviewTest(unittest.TestCase):
    def setUp(self):
        self.w, self.layer = _window()

    def test_hover_schedules_and_commits_preview(self):
        self.w._on_hover(0, 0, 1)
        self.assertIsNotNone(self.w._fill_preview_pending)
        self.assertTrue(self.w._fill_preview_timer.isActive())
        self.w._commit_fill_preview()
        item = self.w.scene._fill_preview
        self.assertIsNotNone(item)
        self.assertEqual(len(item._cells), 64)

    def test_same_key_reuses_preview(self):
        self.w._on_hover(0, 0, 1)
        self.w._commit_fill_preview()
        key = self.w._fill_preview_key
        self.assertIsNotNone(key)
        self.w._on_hover(0, 0, 1)
        self.assertIsNone(self.w._fill_preview_pending)
        self.assertEqual(self.w._fill_preview_key, key)

    def test_tool_switch_cancels_preview(self):
        self.w._on_hover(0, 0, 1)
        self.w._set_object_tool("brush")
        self.assertIsNone(self.w._fill_preview_pending)
        self.assertIsNone(self.w.scene._fill_preview)
        self.assertFalse(self.w._fill_preview_timer.isActive())

    def test_press_cancels_preview(self):
        self.w._on_hover(0, 0, 1)
        self.w._on_press(0, 0)
        self.assertIsNone(self.w._fill_preview_pending)
        self.assertIsNone(self.w.scene._fill_preview)

    def test_oversized_region_is_not_previewed(self):
        layer = TileLayer(width=200, height=200, name="Ground",
                          cells=[1] * 40000, readonly=False)
        doc = MapDocument(width=200, height=200, tile_w=20, tile_h=20,
                          layers=[layer], tilesets=[])
        self.w.state.doc = doc
        self.w.state.current_layer = layer
        self.w.scene.set_document(doc)
        self.w.view.set_document(doc)
        self.w._on_hover(0, 0, 1)
        self.w._commit_fill_preview()
        self.assertIsNone(self.w._fill_preview_key)

    def test_fill_only_in_selection(self):
        self.w._tile_selection = (2, 2, 4, 4)
        self.w._on_hover(0, 0, 1)
        self.assertIsNone(self.w._fill_preview_pending)
        self.w._on_hover(3, 3, 1)
        self.w._commit_fill_preview()
        item = self.w.scene._fill_preview
        self.assertIsNotNone(item)
        self.assertTrue(all(2 <= c <= 5 and 2 <= r <= 5
                            for c, r in item._cells))


if __name__ == "__main__":
    unittest.main()
