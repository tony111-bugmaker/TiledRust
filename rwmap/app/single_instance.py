"""单实例转发：双击 .tmx 时把路径交给已运行的窗口，在新标签打开。

Windows 文件关联每双击一次都会启动一个新进程。用 QLocalServer（命名管道）
让第一个实例监听，后续进程连接并把路径发过去后自行退出，避免开多个窗口。
不依赖本地 AI 控制服务的端口/开关。
"""
from __future__ import annotations

import getpass
import json
import time
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

# 每个用户一个管道名，避免多用户会话互相干扰
_SERVER_NAME = f"rwmap-single-instance-{getpass.getuser()}"


def send_to_running(path: Path, timeout_ms: int = 2000) -> bool:
    """尝试把地图路径发给已运行实例。成功返回 True（调用方应退出）。"""
    sock = QLocalSocket()
    sock.connectToServer(_SERVER_NAME)
    if not sock.waitForConnected(timeout_ms):
        return False
    payload = json.dumps({"path": str(path)}, ensure_ascii=False) + "\n"
    sock.write(payload.encode("utf-8"))
    # 发送进程此时还没进 app.exec()，没有事件循环；waitForBytesWritten 在
    # 此状态下会误报 False。用 processEvents 泵送直到写空，确保数据送达。
    sock.flush()
    deadline = time.monotonic() + timeout_ms / 1000
    while sock.bytesToWrite() > 0 and time.monotonic() < deadline:
        QCoreApplication.processEvents()
        time.sleep(0.01)
    ok = sock.bytesToWrite() == 0
    sock.disconnectFromServer()
    return ok


class InstanceServer(QObject):
    """主实例持有：监听命名管道，收到路径后 emit mapRequested。"""

    mapRequested = Signal(Path)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._server = QLocalServer(self)
        # 连接失败才说明没有活跃实例；此时清掉可能残留的陈旧管道
        probe = QLocalSocket()
        probe.connectToServer(_SERVER_NAME)
        if not probe.waitForConnected(300):
            QLocalServer.removeServer(_SERVER_NAME)
        probe.disconnectFromServer()
        if not self._server.listen(_SERVER_NAME):
            self._listen_error = self._server.errorString()
        else:
            self._listen_error = ""
        self._server.newConnection.connect(self._on_new_connection)

    @property
    def listen_error(self) -> str:
        return self._listen_error

    def _on_new_connection(self):
        while self._server.hasPendingConnections():
            sock = self._server.nextPendingConnection()
            sock.readyRead.connect(lambda s=sock: self._read(sock=s))

    def _read(self, sock: QLocalSocket):
        raw = bytes(sock.readAll()).decode("utf-8", errors="replace").strip()
        sock.disconnectFromServer()
        if not raw:
            return
        try:
            data = json.loads(raw.splitlines()[-1])
            path = Path(data["path"])
        except (ValueError, KeyError, TypeError):
            return
        if path.is_file():
            self.mapRequested.emit(path)
