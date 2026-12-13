"""应用生命周期。支持 --no-sample（不自动打开示例）与 --probe（无 GUI 跑探针）。"""
from __future__ import annotations

import faulthandler
import sys
import traceback
from pathlib import Path

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from ..utils.log import get_logger


def _app_icon() -> QIcon:
    """发行版/源码版都能定位到 logo/logo-512.png；缺失时返回空图标。"""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", "."))
    else:
        base = Path(__file__).resolve().parents[2]
    path = base / "logo" / "logo-512.png"
    return QIcon(str(path)) if path.exists() else QIcon()


def _map_from_argv(argv: list[str]) -> Path | None:
    """取命令行里第一个存在的 .tmx 路径（Windows 双击文件关联走这里）。"""
    for arg in argv[1:]:
        if arg.startswith("--"):
            continue
        try:
            path = Path(arg).expanduser()
        except (TypeError, OSError, ValueError):
            continue
        if path.is_file() and path.suffix.lower() in {".tmx", ".xml"}:
            return path
    return None


def _enable_crash_trace() -> None:
    """把致命信号（含 0xc00000fd 栈溢出）的 Python 栈写入日志。

    Windows 的 WER 报告只有 dll 偏移，看不到 Python 函数名；faulthandler
    在解释器层直接 dump，能定位到触发递归的具体槽。文件每次启动覆写，
    只保留最后一次崩溃现场，正常退出无副作用。
    """
    try:
        from ..utils.log import LOG_DIR
        path = Path(LOG_DIR) / "crash_traceback.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        handle = open(path, "w", encoding="utf-8", buffering=1)
        faulthandler.enable(file=handle, all_threads=True)
    except Exception:
        try:
            faulthandler.enable()
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    _enable_crash_trace()
    argv = list(sys.argv if argv is None else argv)
    if "--probe" in argv:
        from ..probe.probe_report import main as probe_main
        return probe_main()

    initial_map = _map_from_argv(argv)

    app = QApplication(argv)
    app.setApplicationName("rwmap")
    app.setOrganizationName("rwmap")
    app.setWindowIcon(_app_icon())

    logger = get_logger("rwmap.app")
    try:
        from .main_window import MainWindow
        from .single_instance import InstanceServer, send_to_running

        # 双击第二张 .tmx 会启动新进程：把路径转给已运行实例后自行退出，
        # 由老窗口在新标签打开，避免弹出第二个窗口。
        if initial_map is not None and send_to_running(initial_map):
            return 0

        instance_server = InstanceServer()  # 保持引用，不能被 GC
        # 有命令行地图时打开它；否则按原逻辑自动打开示例（--no-sample 关闭）
        window = MainWindow(auto_open=not initial_map and "--no-sample" not in argv,
                            initial_map=initial_map)
        # 后续转发来的地图：一律在现有窗口里开新标签
        instance_server.mapRequested.connect(lambda p: window._open_async(p))
        window.show()
        return app.exec()
    except Exception:  # noqa: BLE001
        detail = traceback.format_exc()
        logger.error("启动失败\n%s", detail)
        try:
            QMessageBox.critical(None, "启动失败", detail[-1200:])
        except Exception:  # noqa: BLE001
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
