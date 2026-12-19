"""协作对话框：创建房间 / 加入房间 / 当前房间。

只做交互与展示，网络动作由主窗口调用 RoomHost / RoomClient 完成。
"""
from __future__ import annotations

import socket

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QApplication, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QSpinBox, QTextEdit, QVBoxLayout, QWidget,
)

from ..net.room import local_identity, normalize_address


def _local_ips() -> list[str]:
    """列出本机 IPv4 / IPv6，供房主复制给成员。"""
    ips = []
    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None):
            ip = info[4][0]
            # fe80:: 是链路本地地址，只能同网段用且要带作用域，跨机器联机基本连不上，
            # 不放进列表避免误导；127./::1 同理（本机测试项单独置顶）。
            if (ip not in ips and not ip.startswith("127.") and ip != "::1"
                    and not ip.lower().startswith("fe80:")):
                ips.append(ip)
    except Exception:
        pass
    if not ips:
        ips = ["127.0.0.1"]
    return ips


class CreateRoomDialog(QDialog):
    """创建房间：人数、密码、端口、本机名字。确认后主窗口开服务。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("创建房间")
        self.setMinimumWidth(420)
        ident = local_identity()
        suggested = ident.get("name") or "房主"

        form = QFormLayout()
        self.e_name = QLineEdit(suggested)
        self.e_name.setPlaceholderText("联机时显示的名字")
        form.addRow("本机名字", self.e_name)

        self.sp_players = QSpinBox()
        self.sp_players.setRange(2, 32)
        self.sp_players.setValue(8)
        self.sp_players.setSuffix(" 人")
        form.addRow("房间人数", self.sp_players)

        self.e_password = QLineEdit()
        self.e_password.setPlaceholderText("成员加入时需输入")
        form.addRow("房间密码", self.e_password)

        self.sp_port = QSpinBox()
        self.sp_port.setRange(1024, 65535)
        self.sp_port.setValue(8766)
        form.addRow("端口", self.sp_port)

        ips = _local_ips()
        # 本机测试地址置顶，且不接入下拉（避免被误当成公网地址发给别人）
        self.cmb_ips = QComboBox()
        self.cmb_ips.addItems(["127.0.0.1（本机测试）"] + ips)
        self.cmb_ips.setToolTip("选一个地址，点右边按钮复制到剪贴板")
        self.btn_copy_ip = QPushButton("复制地址")
        self.btn_copy_ip.clicked.connect(self._copy_address)
        ip_row = QHBoxLayout()
        ip_row.addWidget(self.cmb_ips, 1)
        ip_row.addWidget(self.btn_copy_ip)
        form.addRow("本机地址", ip_row)

        tip = QLabel("公网联机需在路由器/防火墙放行上面端口；IPv6 用全局地址直连。"
                     "同房联机复制 127.0.0.1 那行，异地联机复制 2/3 开头的全局 IPv6。")
        tip.setWordWrap(True)
        tip.setStyleSheet("color:#888; font-size:12px;")

        self.btn_ok = QPushButton("确认创建")
        self.btn_cancel = QPushButton("取消")
        self.btn_ok.clicked.connect(self.accept)
        self.btn_cancel.clicked.connect(self.reject)
        btns = QHBoxLayout()
        btns.addStretch(1)
        btns.addWidget(self.btn_cancel)
        btns.addWidget(self.btn_ok)

        root = QVBoxLayout(self)
        root.addLayout(form)
        root.addWidget(tip)
        root.addLayout(btns)

    def _copy_address(self):
        text = self.cmb_ips.currentText()
        # 下拉里带中文说明，只取第一段纯 IP
        addr = text.split("（", 1)[0].strip()
        QApplication.clipboard().setText(addr)
        self.btn_copy_ip.setText("已复制 ✓")
        QTimer.singleShot(1500, lambda: self.btn_copy_ip.setText("复制地址"))

    def values(self) -> dict:
        return {
            "name": self.e_name.text().strip() or "房主",
            "max_players": self.sp_players.value(),
            "password": self.e_password.text().strip(),
            "port": self.sp_port.value(),
        }


class JoinRoomDialog(QDialog):
    """加入房间：地址、端口、密码、名字、加入键。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("加入房间")
        self.setMinimumWidth(420)
        ident = local_identity()
        suggested = ident.get("name") or "玩家"

        form = QFormLayout()
        self.e_address = QLineEdit()
        self.e_address.setPlaceholderText("IPv6 地址 / 域名 / IP")
        form.addRow("房间地址", self.e_address)

        self.sp_port = QSpinBox()
        self.sp_port.setRange(1, 65535)
        self.sp_port.setValue(8766)
        form.addRow("端口", self.sp_port)

        self.e_password = QLineEdit()
        self.e_password.setPlaceholderText("房主设置的房间密码")
        form.addRow("房间密码", self.e_password)

        self.e_name = QLineEdit(suggested)
        self.e_name.setPlaceholderText("联机时显示的名字")
        form.addRow("本机名字", self.e_name)

        self.lbl_status = QLabel("")
        self.lbl_status.setStyleSheet("color:#888;")
        self.lbl_hint = QLabel("")
        self.lbl_hint.setWordWrap(True)
        self.lbl_hint.setStyleSheet("color:#888; font-size:12px;")
        self.e_address.textChanged.connect(self._on_address_changed)

        self.btn_join = QPushButton("加入")
        self.btn_cancel = QPushButton("取消")
        self.btn_join.clicked.connect(self.accept)
        self.btn_cancel.clicked.connect(self.reject)
        btns = QHBoxLayout()
        btns.addStretch(1)
        btns.addWidget(self.btn_cancel)
        btns.addWidget(self.btn_join)

        root = QVBoxLayout(self)
        root.addLayout(form)
        root.addWidget(self.lbl_hint)
        root.addWidget(self.lbl_status)
        root.addLayout(btns)

    def _on_address_changed(self, text: str):
        addr, err = normalize_address(text)
        if err:
            self.lbl_hint.setText(f"地址提示：{err}")
        elif addr and addr != text.strip():
            self.lbl_hint.setText(f"将连接到：{addr}")
        else:
            self.lbl_hint.setText("")

    def set_status(self, text: str, ok: bool = False) -> None:
        self.lbl_status.setText(text)
        self.lbl_status.setStyleSheet(
            "color:#2c7;" if ok else "color:#c0392b;")

    def values(self) -> dict:
        return {
            "address": self.e_address.text().strip(),
            "port": self.sp_port.value(),
            "password": self.e_password.text().strip(),
            "name": self.e_name.text().strip() or "玩家",
        }


class CurrentRoomDialog(QDialog):
    """当前房间：房间基本信息、成员、操作日志、管理按钮。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("当前房间")
        self.resize(620, 520)

        self.lbl_status = QLabel("未连接")
        self.lbl_status.setStyleSheet("color:#888; font-size:14px;")
        self.lbl_info = QLabel("")
        self.lbl_info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.lbl_info.setWordWrap(True)

        self.txt_members = QTextEdit()
        self.txt_members.setReadOnly(True)
        self.txt_members.setMaximumHeight(150)
        self.txt_log = QTextEdit()
        self.txt_log.setReadOnly(True)

        self.btn_leave = QPushButton("断开 / 离开房间")
        btns = QHBoxLayout()
        btns.addStretch(1)
        btns.addWidget(self.btn_leave)

        root = QVBoxLayout(self)
        root.addWidget(self.lbl_status)
        root.addWidget(self.lbl_info)
        root.addWidget(QLabel("房间成员"))
        root.addWidget(self.txt_members)
        root.addWidget(QLabel("操作日志"))
        root.addWidget(self.txt_log)
        root.addLayout(btns)

    def set_status(self, text: str, color: str = "#2c7") -> None:
        self.lbl_status.setText(text)
        self.lbl_status.setStyleSheet(f"color:{color}; font-size:14px;")

    def set_info(self, lines: list[str]) -> None:
        self.lbl_info.setText("\n".join(lines))

    def set_members(self, lines: list[str]) -> None:
        self.txt_members.setPlainText("\n".join(lines) if lines else "（暂无成员）")

    def set_log(self, lines: list[str]) -> None:
        self.txt_log.setPlainText("\n".join(lines) if lines else "（暂无操作）")

    def append_log(self, line: str) -> None:
        cur = self.txt_log.toPlainText()
        self.txt_log.setPlainText((cur + "\n" + line) if cur else line)
