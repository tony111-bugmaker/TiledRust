"""回归：地图 sceneRect 改为「内容框 + 四周各一视口」，且内容框含对象。"""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import unittest  # noqa: E402

from PySide6.QtCore import QPoint  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from rwmap.app.main_window import MainWindow  # noqa: E402
from rwmap.document.layer import ObjectLayer  # noqa: E402
from rwmap.document.map_document import MapDocument  # noqa: E402
from rwmap.document.map_object import MapObject  # noqa: E402
from rwmap.document.properties import PropertyBag  # noqa: E402


class MapDynamicBoundsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.w = MainWindow(auto_open=False)
        cls.w.resize(1000, 700)
        cls.w.show()
        QApplication.processEvents()

    def _setup_doc(self, x=5000.0, y=3000.0):
        obj = MapObject(object_id=1, name="远处对象", type_="unitDetect",
                        shape="point", x=x, y=y,
                        properties=PropertyBag(values={"id": "1"}))
        layer = ObjectLayer(name="Triggers", objects=[obj])
        doc = MapDocument(width=32, height=20, layers=[layer])
        self.w.state.doc = doc
        self.w.scene.set_document(doc)
        self.w.view.set_document(doc)
        QApplication.processEvents()
        self.w.view._fit_if_ready()
        QApplication.processEvents()
        return doc, layer, obj

    def test_scene_rect_includes_objects_outside_map(self):
        self._setup_doc()
        content = self.w.scene._content_rect()
        self.assertGreater(content.right(), 5000,
                           "地图外对象必须计入内容框，否则会被整层剔除")
        self.assertGreater(self.w.scene.sceneRect().right(), content.right())

    def test_scene_rect_is_content_plus_one_viewport(self):
        self._setup_doc()
        content = self.w.scene._content_rect()
        r = self.w.scene.sceneRect()
        vp = self.w.view.viewport()
        z = max(self.w.view.transform().m11(), 0.05)
        self.assertAlmostEqual(r.left(), content.left() - vp.width() / z, delta=2)
        self.assertAlmostEqual(r.top(), content.top() - vp.height() / z, delta=2)
        self.assertAlmostEqual(r.right(), content.right() + vp.width() / z, delta=2)
        self.assertAlmostEqual(r.bottom(), content.bottom() + vp.height() / z, delta=2)

    def test_scene_rect_shrinks_when_object_moved_back(self):
        doc, layer, obj = self._setup_doc()
        before = self.w.scene.sceneRect()
        self.assertGreater(before.right(), 5000)
        obj.x, obj.y = 10.0, 10.0
        self.w.scene.refresh_objects()
        after = self.w.scene.sceneRect()
        self.assertLess(after.right(), before.right() - 1000,
                        "对象拖回后平移范围应收缩，不是只增不减")

    def test_zoom_still_keeps_mouse_anchor_with_dynamic_bounds(self):
        self._setup_doc()
        pos = QPoint(410, 300)
        for delta in (120, 120, -120, -120, 120):
            before = self.w.view.mapToScene(pos)
            self.w.view.zoom_at(pos, delta)
            after = self.w.view.mapToScene(pos)
            self.assertLess((after - before).manhattanLength(), 0.01,
                            f"动态 sceneRect 不应破坏缩放锚点 delta={delta}")


if __name__ == "__main__":
    unittest.main()
