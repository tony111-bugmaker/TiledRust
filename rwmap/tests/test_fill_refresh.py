"""填充刷新分级与选区落笔回归。"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import unittest  # noqa: E402
from unittest import mock  # noqa: E402

from PySide6.QtWidgets import QApplication  # noqa: E402

from rwmap.document.layer import TileLayer  # noqa: E402
from rwmap.document.map_document import MapDocument  # noqa: E402


def _window(w=100, h=100):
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
    win.state.tool_id = "fill"
    win.scene.set_document(doc)
    win.view.set_document(doc)
    return win, layer, doc


class FillRefreshTest(unittest.TestCase):
    def test_large_fill_uses_full_layer_invalidate(self):
        w, layer, _ = _window()
        with mock.patch.object(w.scene, "refresh_layer") as refresh:
            w._refresh_layer(layer, [(c, r) for r in range(100)
                                     for c in range(100)])
        self.assertEqual(refresh.call_count, 1)
        self.assertIsNone(refresh.call_args.args[1])

    def test_small_fill_keeps_cell_list(self):
        w, layer, _ = _window()
        cells = [(0, 0), (1, 0), (0, 1)]
        with mock.patch.object(w.scene, "refresh_layer") as refresh:
            w._refresh_layer(layer, cells)
        self.assertEqual(refresh.call_args.args[1], cells)

    def test_large_fill_notes_minimap_rect_not_cells(self):
        w, layer, _ = _window()
        mm = mock.Mock()
        w.minimap_dock = mm
        cells = [(c, r) for r in range(100) for c in range(100)]
        with mock.patch.object(w.scene, "refresh_layer"):
            w._refresh_layer(layer, cells)
        mm.minimap.note_dirty_rect.assert_called_once_with((0, 0, 99, 99))
        mm.minimap.note_dirty_cells.assert_not_called()

    def test_fill_respects_tile_selection(self):
        w, layer, _ = _window(w=8, h=8)
        layer.cells[:] = [1] * 64
        w._tile_selection = (2, 2, 4, 4)
        w._do_fill(layer, 3, 3)
        for r in range(8):
            for c in range(8):
                expected = 9 if 2 <= c <= 5 and 2 <= r <= 5 else 1
                self.assertEqual(layer.cells[r * 8 + c], expected)
        self.assertEqual(w.state.undo_stack.count(), 1)


if __name__ == "__main__":
    unittest.main()
