"""文字正文恒屏幕字号回归（铁锈 mapText 行为）。

文字对象缩放时：背景框随地图缩放，但正文字号始终按屏幕像素解释，
与游戏内 mapText 的 textSize 一致；正文也不得烘焙进缓存位图。
"""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF, Qt  # noqa: E402
from PySide6.QtGui import QImage, QPainter, QTransform  # noqa: E402
from PySide6.QtWidgets import QApplication, QStyleOptionGraphicsItem  # noqa: E402

_app = QApplication.instance() or QApplication([])

from rwmap.document.layer import ObjectLayer  # noqa: E402
from rwmap.document.map_document import MapDocument  # noqa: E402
from rwmap.document.map_object import MapObject  # noqa: E402
import rwmap.view.object_layer_item as oli  # noqa: E402


def _render(item, scale: float) -> QImage:
    w, h = 260, 90
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setTransform(QTransform().scale(scale, scale))
    # 场景 (0,0) 对齐设备 (0,0)，文字框左上角始终在视口内。
    opt = QStyleOptionGraphicsItem()
    opt.exposedRect = QRectF(0, 0, w / scale, h / scale)
    item.paint(p, opt)
    p.end()
    return img


def _dark_bbox(img: QImage):
    xs, ys = [], []
    for y in range(img.height()):
        for x in range(img.width()):
            c = img.pixelColor(x, y)
            if c.alpha() > 0 and c.red() < 90 and c.green() < 90 and c.blue() < 90:
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def _item():
    doc = MapDocument(path=None)
    doc.tile_w = doc.tile_h = 20
    doc.width, doc.height = 10, 10
    doc.resolver = None
    obj = MapObject(object_id=1, shape="text", x=0, y=0,
                    width=200, height=60, text="HI",
                    text_style={"fontfamily": "sans-serif", "pixelsize": "24",
                                "color": "#000000", "bold": "1",
                                "halign": "left", "valign": "top", "wrap": "0"})
    # 凑够整层缓存阈值，才能检查缓存里没有烘焙正文。
    objs = [obj] + [MapObject(object_id=i + 2, shape="rect",
                              x=400 + i * 8, y=0, width=4, height=4)
                    for i in range(210)]
    return oli.ObjectLayerItem(ObjectLayer(name="T", objects=objs), doc), obj


class TextScreenSizeTest(unittest.TestCase):
    def test_font_height_constant_across_zoom(self):
        item, _obj = _item()
        b1 = _dark_bbox(_render(item, 1.0))
        b2 = _dark_bbox(_render(item, 2.0))
        self.assertIsNotNone(b1)
        self.assertIsNotNone(b2)
        h1, h2 = b1[3] - b1[1], b2[3] - b2[1]
        self.assertGreater(h1, 8)
        self.assertLessEqual(abs(h1 - h2), 3,
                             f"字号应恒屏幕像素：1x 高 {h1}，2x 高 {h2}")

    def test_text_not_baked_into_cache(self):
        item, _obj = _item()
        cache = item._ensure_cache(False)
        self.assertIsNotNone(cache)
        # 缓存块里不应有黑色正文字素。
        black = sum(1 for y in range(cache.height()) for x in range(cache.width())
                    if (lambda c: c.alpha() > 0 and c.red() < 90
                        and c.green() < 90 and c.blue() < 90)(cache.pixelColor(x, y)))
        self.assertEqual(black, 0, "正文不得烘焙进随视图缩放的缓存")

    def test_text_draws_outside_small_frame(self):
        """框很小时正文溢出框外，不能被裁掉。"""
        doc = MapDocument(path=None)
        doc.tile_w = doc.tile_h = 20
        doc.width = doc.height = 10
        doc.resolver = None
        obj = MapObject(object_id=2, shape="text", x=100, y=100,
                        width=30, height=20, text="LONGTEXT",
                        text_style={"fontfamily": "sans-serif", "pixelsize": "24",
                                    "color": "#000000", "halign": "left",
                                    "valign": "top", "wrap": "1"})
        item = oli.ObjectLayerItem(ObjectLayer(name="T", objects=[obj]), doc)
        img = QImage(400, 120, QImage.Format_ARGB32)
        img.fill(Qt.white)
        p = QPainter(img)
        p.setTransform(QTransform().scale(1.0, 1.0))
        p.translate(-90, -90)
        opt = QStyleOptionGraphicsItem()
        opt.exposedRect = QRectF(90, 90, 400, 120)
        item.paint(p, opt)
        p.end()
        # 场景 x=100 → 屏幕 x=10；框右边界 x=40。正文若被裁，x>45 没有黑像素。
        outside = sum(1 for y in range(120) for x in range(45, 400)
                      if (lambda c: c.red() < 90 and c.green() < 90
                          and c.blue() < 90)(img.pixelColor(x, y)))
        self.assertGreater(outside, 20, "正文应能溢出文字框继续显示")

    def test_short_frame_keeps_text_horizontal(self):
        """框比文字短时仍横排，不因自动换行把每个字折成竖排。"""
        obj = MapObject(object_id=3, shape="text", x=0, y=0,
                        width=20, height=60, text="你好你好",
                        text_style={"fontfamily": "sans-serif", "pixelsize": "24",
                                    "color": "#000000", "halign": "left",
                                    "valign": "top", "wrap": "1"})
        img = QImage(400, 160, QImage.Format_ARGB32)
        img.fill(Qt.white)
        p = QPainter(img)
        oli.draw_text_object(p, obj, QRectF(0, 0, 20, 60), QTransform())
        p.end()
        b = _dark_bbox(img)
        self.assertIsNotNone(b)
        w, h = b[2] - b[0], b[3] - b[1]
        self.assertGreater(w, h * 2,
                           f"短框内文字应横排溢出，实际 bbox {w}x{h}")

    def test_manual_newline_still_works(self):
        """去掉自动折行后，文本里的手动换行 \n 仍应生效。"""
        def height_of(text):
            obj = MapObject(object_id=4, shape="text", x=0, y=0,
                            width=200, height=60, text=text,
                            text_style={"fontfamily": "sans-serif",
                                        "pixelsize": "24", "color": "#000000",
                                        "halign": "left", "valign": "top",
                                        "wrap": "0"})
            img = QImage(400, 160, QImage.Format_ARGB32)
            img.fill(Qt.white)
            p = QPainter(img)
            oli.draw_text_object(p, obj, QRectF(0, 0, 200, 60), QTransform())
            p.end()
            b = _dark_bbox(img)
            return b[3] - b[1] if b else 0
        self.assertGreater(height_of("AB\nCD"), height_of("AB") * 1.5)

    def test_font_size_from_style(self):
        self.assertEqual(oli.text_font("sans-serif", 24, True, False,
                                       False, False).pixelSize(), 24)


if __name__ == "__main__":
    unittest.main()
