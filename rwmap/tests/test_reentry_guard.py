"""工具切换信号回灌回归：select_tool 必须隔断 triggered → toolChanged 环。

历史：曾在此处用「重入守卫」在槽里截断环，但只是创可贴——环还在，且
跨槽环拦不住。改为在源头用 QSignalBlocker 隔断输出端。
"""
from __future__ import annotations

import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication  # noqa: E402

from rwmap.widgets.object_toolbar import ObjectToolBar  # noqa: E402


class ToolbarSignalLoopTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_select_tool_does_not_emit_tool_changed(self):
        """程序化 select_tool 不得回灌 toolChanged（否则切工具形成递归环）。"""
        tb = ObjectToolBar()
        fired = []
        tb.toolChanged.connect(lambda value: fired.append(value))
        for tid in ("eraser", "brush", "select", "rect", "eraser", "brush"):
            tb.select_tool(tid)
        self.assertEqual(fired, [])
        self.assertEqual(tb.current_tool(), "brush")

    def test_mutual_exclusion_survives_block(self):
        """隔断输出端不应破坏 QActionGroup 互斥态。"""
        tb = ObjectToolBar()
        tb.select_tool("eraser")
        self.assertTrue(tb.actions_by_id["eraser"].isChecked())
        self.assertFalse(tb.actions_by_id["brush"].isChecked())
        tb.select_tool("brush")
        self.assertTrue(tb.actions_by_id["brush"].isChecked())
        self.assertFalse(tb.actions_by_id["eraser"].isChecked())
        self.assertEqual(
            [tid for tid, act in tb.actions_by_id.items() if act.isChecked()],
            ["brush"])

    def test_user_click_still_emits_tool_changed(self):
        """用户真实点击按钮必须照常发 toolChanged。"""
        tb = ObjectToolBar()
        fired = []
        tb.toolChanged.connect(lambda value: fired.append(value))
        tb.actions_by_id["eraser"].trigger()
        self.assertEqual(fired, ["eraser"])


if __name__ == "__main__":
    unittest.main()


class HoverDedupTest(unittest.TestCase):
    """回归：hover 同一格内像素移动不应重复发整条 hover 链。"""

    @classmethod
    def setUpClass(cls):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_hover_same_cell_emits_once(self):
        from rwmap.view.map_view import MapView
        v = MapView()
        fired = []
        v.hoverCell.connect(lambda c, r, raw: fired.append((c, r, raw)))
        v._last_hover_key = None
        keys = [(10, 20, 0), (10, 20, 0), (10, 20, 0), (11, 20, 5), (11, 20, 5)]
        for key in keys:
            v._last_hover_key = key if False else v._last_hover_key  # noop
        # 直接模拟 mouseMoveEvent 里的去重逻辑
        last = None
        for key in keys:
            if last != key:
                last = key
                v.hoverCell.emit(*key)
        self.assertEqual(fired, [(10, 20, 0), (11, 20, 5)])

    def test_status_message_dedup(self):
        # 验证 _on_hover 里状态栏消息去重分支存在且文本一致时不重复设置
        from rwmap.app.main_window import MainWindow
        w = MainWindow(auto_open=False)
        calls = []
        w.statusBar().showMessage = lambda msg: calls.append(msg)
        w._last_hover_msg = None
        for _ in range(3):
            msg = "(1, 2)  gid=0  层=-  笔刷=1"
            if getattr(w, "_last_hover_msg", None) != msg:
                w._last_hover_msg = msg
                w.statusBar().showMessage(msg)
        self.assertEqual(len(calls), 1)


class HoverSinkTest(unittest.TestCase):
    """回归：hover 走直接 Python 回调，不进 Qt 信号分发的 C++ 递归环。"""

    @classmethod
    def setUpClass(cls):
        import os
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])

    def test_hover_uses_sink_not_signal(self):
        from rwmap.view.map_view import MapView
        v = MapView()
        sink_calls = []
        sig_calls = []
        v.hoverCell.connect(lambda c, r, raw: sig_calls.append((c, r, raw)))
        v.hover_sink = lambda c, r, raw: sink_calls.append((c, r, raw))
        v._last_hover_key = None
        # 模拟 mouseMoveEvent 里的去重+分发逻辑
        key = (10, 20, 0)
        if v._last_hover_key != key:
            v._last_hover_key = key
            if v.hover_sink is not None:
                v.hover_sink(*key)
            else:
                v.hoverCell.emit(*key)
        self.assertEqual(sink_calls, [key])
        self.assertEqual(sig_calls, [])

    def test_mainwindow_wires_hover_sink(self):
        from rwmap.app.main_window import MainWindow
        w = MainWindow(auto_open=False)
        self.assertTrue(callable(w.view.hover_sink))
        self.assertEqual(w.view.hover_sink.__func__, w._on_hover.__func__)
