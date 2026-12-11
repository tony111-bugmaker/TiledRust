"""批量区域写入回归：副作用与逐格写入一致，且撤销语义不变。"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import unittest  # noqa: E402

from PySide6.QtWidgets import QApplication  # noqa: E402

from rwmap.document.layer import TileLayer  # noqa: E402
from rwmap.document.map_document import MapDocument  # noqa: E402


def _state(w=8, h=8):
    from rwmap.app.app_state import AppState
    layer = TileLayer(width=w, height=h, name="Ground",
                      cells=[1] * (w * h), readonly=False)
    doc = MapDocument(width=w, height=h, tile_w=20, tile_h=20,
                      layers=[layer], tilesets=[])
    app = QApplication.instance() or QApplication([])
    state = AppState()
    state.open_document(doc)
    state.profile.write_enabled = True
    return state, layer, doc


class BatchWriteTest(unittest.TestCase):
    def test_batch_matches_per_cell_side_effects(self):
        a, la, _ = _state()
        b, lb, _ = _state()
        cells = [(c, r, 9) for r in range(2) for c in range(3)]

        a.begin_region_stroke(la, lambda *_: None, text="填充")
        for c, r, new in cells:
            a.write_region_cell(c, r, new)
        ra = a.end_stroke()

        b.begin_region_stroke(lb, lambda *_: None, text="填充")
        b.write_region_cells(cells)
        rb = b.end_stroke()

        self.assertEqual(la.cells, lb.cells)
        self.assertEqual(ra["bounds"], rb["bounds"])

    def test_batch_skips_noop_and_updates_bounds(self):
        state, layer, _ = _state()
        state.begin_region_stroke(layer, lambda *_: None, text="填充")
        state.write_region_cells([(0, 0, 1), (3, 4, 7), (2, 1, 5)])
        stroke = state._stroke
        self.assertEqual(len(stroke["changes"]), 2)
        self.assertEqual(stroke["bounds"], [2, 1, 3, 4])
        self.assertEqual(stroke["pending_refresh"], [(3, 4), (2, 1)])

    def test_large_fill_undo_redo_restores_exactly(self):
        from rwmap.app.main_window import MainWindow
        from rwmap.app.app_state import AppState
        app = QApplication.instance() or QApplication([])
        w = MainWindow(auto_open=False)
        layer = TileLayer(width=64, height=64, name="Ground",
                          cells=[1] * 4096, readonly=False)
        doc = MapDocument(width=64, height=64, tile_w=20, tile_h=20,
                          layers=[layer], tilesets=[])
        w.state.doc = doc
        w.state.current_layer = layer
        w.state.profile.write_enabled = True
        w.state.tool_id = "fill"   # AppState.tool 是按 tool_id 取工具的只读属性
        w.state.brush_gid = 9
        w.scene.set_document(doc)
        w.view.set_document(doc)
        before = list(layer.cells)

        w._do_fill(layer, 0, 0)
        self.assertEqual(set(layer.cells), {9})
        self.assertEqual(w.state.undo_stack.count(), 1)
        w.state.undo_stack.undo()
        self.assertEqual(layer.cells, before)
        w.state.undo_stack.redo()
        self.assertEqual(set(layer.cells), {9})


if __name__ == "__main__":
    unittest.main()
