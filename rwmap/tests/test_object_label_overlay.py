"""对象名称标签改为独立覆盖层后的防截断回归。

旧实现把标签烘焙进 640 场景单位的缓存块，长标签尾巴会被 QImage 边界裁掉，
看起来像「从瓦片分界线开始不显示」。这里用跨块边界的长名字对象渲染一次，
锁住：块图里没有文字像素、屏幕上边界右侧仍有文字、关显示名称后文字消失。
"""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QImage, QPainter, QTransform  # noqa: E402
from PySide6.QtWidgets import QApplication, QStyleOptionGraphicsItem  # noqa: E402

_app = QApplication.instance() or QApplication([])

from rwmap.document.layer import ObjectLayer  # noqa: E402
from rwmap.document.map_document import MapDocument  # noqa: E402
from rwmap.document.map_object import MapObject  # noqa: E402
import rwmap.view.object_layer_item as oli  # noqa: E402

_LONG_NAME = "LONG_LABEL_ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"


def _render(item, viewport=(400, 120), center=(800.0, 100.0), scale=1.0):
    w, h = viewport
    vx = center[0] - w / (2 * scale)
    vy = center[1] - h / (2 * scale)
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setTransform(QTransform().scale(scale, scale))
    p.translate(-vx, -vy)
    opt = QStyleOptionGraphicsItem()
    opt.exposedRect = QRectF(vx, vy, w / scale, h / scale)
    item.paint(p, opt)
    p.end()
    return img


def _is_label_pixel(color) -> bool:
    r, g, b, a = color.red(), color.green(), color.blue(), color.alpha()
    # 标签色 (255,235,160,230)；对象框色 b=60 被 b>90 排除。
    return a > 0 and r > 200 and g > 170 and 90 < b < 220


def _label_pixels(img, x0, x1, y0, y1) -> int:
    return sum(1 for y in range(max(0, y0), min(img.height(), y1))
               for x in range(max(0, x0), min(img.width(), x1))
               if _is_label_pixel(img.pixelColor(x, y)))


def _item():
    doc = MapDocument(path=None)
    doc.tile_w = doc.tile_h = 20
    doc.width, doc.height = 330, 265
    doc.resolver = None
    # 260 个无名称对象把场景撑到分块缓存阈值以上；只有下面这个对象有标签。
    objs = [
        MapObject(object_id=i, shape="rect",
                  x=(i * 137) % 14000 - 7000,
                  y=(i * 89) % 14000 - 7000,
                  width=20.0, height=20.0)
        for i in range(260)
    ]
    named = MapObject(object_id=999, name=_LONG_NAME, shape="rect",
                      x=630.0, y=100.0, width=10.0, height=10.0)
    objs.append(named)
    item = oli.ObjectLayerItem(ObjectLayer(name="T", objects=objs), doc)
    item._scale = 1.0
    assert item._use_tile_cache()
    return item, named


class LabelOverlayTest(unittest.TestCase):
    def test_long_label_is_not_clipped_at_cache_boundary(self):
        item, _named = _item()
        img = _render(item)
        # 视口 x=600..1000，块边界 640 在屏幕 x=40。对象本身/框线不在这个
        # y 区间（框在 y=100..110，屏幕 y=60..70），所以这里只可能是标签。
        before_boundary = _label_pixels(img, 28, 40, 10, 60)
        after_boundary = _label_pixels(img, 41, 300, 10, 60)
        self.assertGreater(before_boundary, 0, "标签应画到边界左侧")
        self.assertGreater(after_boundary, 0, "长标签尾巴不应被块边界裁掉")

    def test_cache_block_does_not_contain_label_pixels(self):
        item, _named = _item()
        _render(item)
        block = item._tile_cache[(1.0, 0, 0)]
        # 块内场景坐标：标签 x≈628..(>640)、y≈83..96；只检查块内的 x<640 部分。
        baked = _label_pixels(block, 620, 640, 80, 100)
        self.assertEqual(baked, 0, "缓存块不应烘焙名称标签")

    def test_show_names_false_hides_overlay_without_baked_labels(self):
        item, _named = _item()
        shown = _render(item)
        self.assertGreater(_label_pixels(shown, 41, 300, 10, 60), 0)
        item.set_show_names(False)
        hidden = _render(item)
        self.assertEqual(_label_pixels(hidden, 41, 300, 10, 60), 0)

    def test_sprite_cache_reuses_same_text(self):
        a, asc_a, w_a = oli.label_sprite(_LONG_NAME)
        b, asc_b, w_b = oli.label_sprite(_LONG_NAME)
        self.assertIs(a, b)
        self.assertEqual((asc_a, w_a), (asc_b, w_b))

    def test_high_zoom_sprite_is_higher_resolution(self):
        # 8x 下 sprite 必须是 1x 的 8 倍像素，缩放后屏幕 1:1，不出像素块。
        a, asc_a, w_a = oli.label_sprite(_LONG_NAME, scale=1.0)
        b, asc_b, w_b = oli.label_sprite(_LONG_NAME, scale=8.0)
        self.assertEqual(b.width(), a.width() * 8)
        self.assertEqual(b.height(), a.height() * 8)
        self.assertNotEqual(b.width(), a.width(), "高倍率不能用 1x 小图放大")
        # 逻辑尺寸不变：绘制目标矩形 / 裁剪判定仍按场景单位。
        self.assertEqual((asc_a, w_a), (asc_b, w_b))
        self.assertIsNot(a, b, "不同缩放档位应各自缓存")

    def test_high_zoom_label_stays_sharp_in_render(self):
        item, _named = _item()
        img = _render(item, scale=8.0, center=(635.0, 90.0))
        # 标签区域在视口内应可见；像素块问题由 sprite 分辨率测试锁定。
        self.assertGreater(_label_pixels(img, 0, img.width(), 0, img.height()), 0)


if __name__ == "__main__":
    unittest.main()
