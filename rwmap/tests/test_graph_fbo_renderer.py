"""离屏 FBO 连线渲染器的安全回归（默认不创建 GL 上下文）。"""
from __future__ import annotations

import os
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from rwmap.view import graph_fbo_renderer as gfr
from rwmap.view import graph_gpu_renderer as ggr


class ProbeTest(unittest.TestCase):
    def test_offscreen_disabled(self):
        with patch.dict(os.environ, {"QT_QPA_PLATFORM": "offscreen"}):
            ok, reason = gfr.probe_fbo_environment()
        self.assertFalse(ok)
        self.assertIn("offscreen", reason)

    def test_env_zero_disabled(self):
        with patch.dict(os.environ, {"QT_QPA_PLATFORM": "windows",
                                     "RWMAP_GRAPH_FBO": "0"}):
            ok, reason = gfr.probe_fbo_environment()
        self.assertFalse(ok)
        self.assertIn("RWMAP_GRAPH_FBO", reason)

    def test_windows_default_is_qpainter(self):
        """默认必须回退 QPainter：FBO 贴图异常时 QPainter 路径也被跳过。"""
        with patch.dict(os.environ, {"QT_QPA_PLATFORM": "windows",
                                     "RWMAP_GRAPH_FBO": ""}):
            ok, reason = gfr.probe_fbo_environment()
        self.assertFalse(ok)
        self.assertIn("默认关闭", reason)

    def test_windows_force_enables_fbo(self):
        with patch.dict(os.environ, {"QT_QPA_PLATFORM": "windows",
                                     "RWMAP_GRAPH_FBO": "force"}):
            ok, reason = gfr.probe_fbo_environment()
        self.assertTrue(ok, reason)

    def test_blank_image_detection(self):
        from PySide6.QtGui import QColor, QImage
        blank = QImage(16, 16, QImage.Format_ARGB32_Premultiplied)
        blank.fill(0)
        self.assertFalse(gfr._image_has_visible_pixels(blank))
        drawn = QImage(16, 16, QImage.Format_ARGB32_Premultiplied)
        drawn.fill(0)
        drawn.setPixelColor(3, 5, QColor(0, 255, 0, 255))
        self.assertTrue(gfr._image_has_visible_pixels(drawn))


class SourceGuardTest(unittest.TestCase):
    def test_no_numpy_import(self):
        """发行版 spec 排除 numpy：FBO 模块不得依赖它。"""
        src = Path(gfr.__file__).read_text(encoding="utf-8")
        self.assertNotIn("import numpy", src)
        self.assertNotIn("from numpy", src)

    def test_edge_quad_triangulation_covers_segment(self):
        """第二段三角形必须从 s1 起，否则 quad 右侧缺口会让曲线变虚线。"""
        src = Path(ggr.__file__).read_text(encoding="utf-8")
        self.assertIn("else if (corner == 3) p = s1e + n * h;", src)

    def test_segment_count_avoids_visible_polyline(self):
        """K=8 时贝塞尔会被画成明显折线；32 段在 8x 缩放下仍平滑。

        顶点数同步跟着段数走，防止改了 shader 里的 K 却忘了 draw call 数量。
        """
        src = Path(ggr.__file__).read_text(encoding="utf-8")
        self.assertIn("const int K = 32;", src)
        self.assertGreaterEqual(ggr.K_SEGMENTS, 32)
        self.assertEqual(ggr.VERTICES_PER_INSTANCE, ggr.K_SEGMENTS * 6 + 3)


    def test_fbo_image_is_materialized_after_done_current(self):
        """Qt/ANGLE 坑：toImage() 返回图不经 constBits 具体化，drawImage 首帧全透明。

        必须在 doneCurrent() 之后调用 constBits()；放前面或改用 copy() 都无效。
        """
        src = Path(gfr.__file__).read_text(encoding="utf-8")
        done = src.index("self.ctx.doneCurrent()", src.index("img = self.fbo.toImage()"))
        bits = src.index("img.constBits()", done)
        self.assertLess(bits - done, 600,
                        "constBits() 必须紧跟在 doneCurrent() 之后（注释可占几行）")


@unittest.skipUnless(os.environ.get("RWMAP_TEST_FBO_GL") == "1",
                     "需显式 RWMAP_TEST_FBO_GL=1 才创建真实 GL 上下文")
class RealGLTest(unittest.TestCase):
    def test_straight_line_is_continuous(self):
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance() or QApplication([])
        self.assertIsNotNone(app)

        renderer = gfr.GraphEdgeFBORenderer()
        try:
            self.assertTrue(renderer.initialize(), renderer.fail_reason)
            edge = ggr.EdgeInstance(
                1, ((20.0, 100.0), (100.0, 100.0),
                    (220.0, 100.0), (300.0, 100.0)),
                (1.0, 1.0, 1.0, 1.0))
            renderer.set_geometry(ggr.pack_edge_instances([edge]), 1)
            img = renderer.render_to_image(320, 200, (1.0, 1.0, 0.0, 0.0))
            self.assertIsNotNone(img)
            # 直线段中间不应出现接缝（alpha 掉到 0）
            # 端点像素落在 SDF 半宽边界上，抗锯齿后 alpha 可能为 0；跳过两端。
            for x in range(21, 300):
                self.assertGreater(img.pixelColor(x, 100).alpha(), 0, f"x={x}")
        finally:
            renderer.cleanup()


if __name__ == "__main__":
    unittest.main()
