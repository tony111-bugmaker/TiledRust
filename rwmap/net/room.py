"""联机房间网络层：线程 + socket + Qt 信号桥，供「协作」菜单使用。

协议沿用 联机测试/rw_room.py 的 JSON 行格式，测试程序的客户端可直接连本房间。
线程只碰 socket 和 emit 信号；所有 Qt 对象在 GUI 线程构造，跨线程用 QueuedConnection。
"""
from __future__ import annotations

import hashlib
import json
import platform
import secrets
import socket
import threading
import uuid
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal

from ..utils.paths import CONFIG_DIR

IDENTITY_FILE = CONFIG_DIR / "collab_identity.json"


def _machine_fp() -> str:
    raw = f"{platform.node()}|{uuid.getnode()}|{platform.platform()}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def local_identity() -> dict:
    """读本机联机身份；首次生成。每个安装一份，重连保持不变。"""
    if IDENTITY_FILE.exists():
        try:
            return json.loads(IDENTITY_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    ident = {"pub": secrets.token_hex(16), "fp": _machine_fp()}
    IDENTITY_FILE.parent.mkdir(parents=True, exist_ok=True)
    IDENTITY_FILE.write_text(json.dumps(ident, ensure_ascii=False, indent=2),
                             encoding="utf-8")
    return ident


def normalize_address(raw: str) -> tuple[str, str]:
    """把用户粘贴的地址清成 socket 能解析的主机名/IP。

    返回 (地址, 错误)。支持完整 URL、带方括号的 IPv6、带端口的写法；
    全角字符转半角，剔除零宽字符，非 ASCII 直接报错（避免 idna 编码崩溃）。
    """
    import unicodedata
    s = (raw or "").strip()
    if not s:
        return "", "地址为空"
    # 剔除零宽 / 不可见字符（常见复制粘贴污染）
    s = "".join(ch for ch in s
                if unicodedata.category(ch) not in ("Cf", "Cc"))
    # 全角 → 半角（全角冒号、全角括号、全角字母数字等）
    s = unicodedata.normalize("NFKC", s).strip()
    if not s:
        return "", "地址为空"
    for prefix in ("http://", "https://"):
        if s.lower().startswith(prefix):
            s = s[len(prefix):]
    s = s.split("/", 1)[0].strip()
    # [IPv6]:端口 或 [IPv6]
    if s.startswith("["):
        end = s.find("]")
        if end > 0:
            host = s[1:end]
            return host, "" if host else "地址为空"
    # 裸 IPv6（含多个冒号）：只留合法字符，杜绝 idna 崩溃
    if s.count(":") >= 2:
        if "%" in s:            # fe80::1%以太网 这类作用域后缀，公网联机用不到
            s = s.split("%", 1)[0]
        if not all(ch in "0123456789abcdefABCDEF:." for ch in s):
            bad = "".join(sorted({ch for ch in s
                                  if ch not in "0123456789abcdefABCDEF:.%"}))
            return "", f"IPv6 地址含非法字符：{bad!r}"
        return s, ""
    # IPv4:端口 或 域名:端口 —— 端口在单独字段，去掉地址里那段
    if s.count(":") == 1:
        host, _, tail = s.rpartition(":")
        if tail.isdigit():
            return host, "" if host else "地址为空"
    if any(ch.isspace() for ch in s):
        return "", "地址里含空格，请检查是否复制多了字符"
    if not s.isascii():
        return "", "地址含中文或特殊字符，请改用 IP 地址或英文域名"
    return s, ""


def _tune_socket(sock: socket.socket) -> None:
    """关掉 Nagle：本协议全是小包，Nagle + 延迟确认会把 RTT 翻倍。

    GitHub 上的实时多人项目（aiohttp / asyncio 文档 / dbxdebug issue #20）
    一致做法：连接 socket 上设 TCP_NODELAY。监听 socket 和已连接 socket 都要设，
    Windows 下 accept 出来的 socket 不继承监听 socket 的选项。
    """
    try:
        sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    except OSError:
        pass
    try:
        if hasattr(socket, "TCP_QUICKACK"):
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_QUICKACK, 1)
    except OSError:
        pass


def _send(conn: socket.socket, obj: dict) -> None:
    conn.sendall((json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8"))


def _recv_lines(conn: socket.socket):
    buf = b""
    while True:
        try:
            chunk = conn.recv(65536)
        except socket.timeout:
            continue
        except (ConnectionError, OSError):
            return
        if not chunk:
            return
        buf += chunk
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            if not line.strip():
                continue
            try:
                yield json.loads(line.decode("utf-8"))
            except Exception:
                pass


class RoomSignals(QObject):
    """所有跨线程通知都走这里；GUI 线程构造，worker 线程 emit。"""
    joined = Signal(dict)          # {"cid","name","host","model"...}
    rejected = Signal(str)         # 拒绝原因
    member_joined = Signal(dict)
    member_left = Signal(dict)
    op = Signal(dict)
    tile_ops = Signal(dict)        # 实时瓦片增量
    obj_ops = Signal(dict)         # 实时对象层快照
    docs_full = Signal(dict)       # 文档结构变化：全量文档替换
    notice = Signal(str)
    kicked = Signal(str)
    disconnected = Signal(str)


def _base_name(name: str) -> str:
    import re
    return re.sub(r"\(\d+\)$", "", (name or "玩家").strip()).strip() or "玩家"


class RoomHost(QObject):
    """房主服务：开房间、分配 id、收操作、广播。"""

    def __init__(self, parent=None, host_name: str = "房主"):
        super().__init__(parent)
        self.signals = RoomSignals(self)
        self._server: socket.socket | None = None
        self._stop = threading.Event()
        self._clients: dict[int, dict] = {}
        self._name_by_pub: dict[str, str] = {}
        self._log: list[dict] = []
        self._next_cid = 1
        self._next_oid = 1
        self._lock = threading.RLock()
        self.password = ""
        self.max_players = 8
        self.port = 0
        self.host_name = host_name or "房主"
        self.docs_payload: dict = {}   # 兜底快照
        self.docs_provider = None      # 每次请求时重新收集房主当前打开的文档

    @property
    def is_running(self) -> bool:
        return self._server is not None

    def snapshot(self) -> dict:
        with self._lock:
            return {
                "role": "房主", "port": self.port, "password": self.password,
                "max_players": self.max_players,
                "members": [{"cid": c["cid"], "name": c["name"], "pub": c["pub"]}
                            for c in self._clients.values()],
                "ops": list(self._log),
            }

    def start(self, port: int, password: str, max_players: int) -> tuple[bool, str]:
        if self._server is not None:
            return False, "房间已开启"
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            _tune_socket(s)
            s.bind(("0.0.0.0", port))
            s.listen(20)
        except Exception as e:
            return False, f"端口 {port} 启动失败：{e}"
        self._server = s
        self.port = port
        self.password = password
        self.max_players = max_players
        self._stop.clear()
        threading.Thread(target=self._accept_loop, args=(s,), daemon=True).start()
        return True, f"房间已开：端口 {port}"

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            clients = list(self._clients.values())
            self._clients.clear()
        for c in clients:
            try:
                c["sock"].shutdown(socket.SHUT_RDWR)
                c["sock"].close()
            except Exception:
                pass
        if self._server is not None:
            try:
                self._server.close()
            except Exception:
                pass
            self._server = None

    def _broadcast(self, obj: dict, exclude: int | None = None) -> None:
        with self._lock:
            targets = [c for cid, c in self._clients.items() if cid != exclude]
        for c in targets:
            try:
                _send(c["sock"], obj)
            except Exception:
                pass

    def broadcast_tile_ops(self, doc: str, layer: str, changes: list) -> None:
        """房主本机产生的瓦片增量：广播给成员，同时记入房主日志。"""
        pkt = {"evt": "tile_ops", "doc": doc, "layer": layer,
               "changes": changes, "from": "房主"}
        self._broadcast(pkt)
        # 房主本机已改过格子，不再 emit 给自己，避免重复入撤销栈。

    def broadcast_docs_full(self, payload: dict) -> None:
        """房主文档结构变化：把全部打开文档推给成员。"""
        pkt = {"evt": "docs_full", "docs": payload.get("docs", []),
               "from": "房主"}
        self._broadcast(pkt)

    def broadcast_obj_ops(self, doc: str, layer: str, objects: list) -> None:
        """房主本机对象层快照：广播给成员。"""
        pkt = {"evt": "obj_ops", "doc": doc, "layer": layer,
               "objects": objects, "from": "房主"}
        self._broadcast(pkt)

    def _unique_name(self, wanted: str, pub: str) -> str:
        base = _base_name(wanted)
        old = self._name_by_pub.get(pub)
        if old and not any(c["name"] == old and c["pub"] != pub
                           for c in self._clients.values()):
            return old
        taken = {c["name"] for c in self._clients.values()}
        name = base
        if name in taken:
            i = 1
            while f"{base}({i})" in taken:
                i += 1
            name = f"{base}({i})"
        self._name_by_pub[pub] = name
        return name

    def _accept_loop(self, server: socket.socket) -> None:
        server.settimeout(0.5)
        while not self._stop.is_set():
            try:
                conn, _addr = server.accept()
                _tune_socket(conn)
            except socket.timeout:
                continue
            except OSError:
                break
            hello = next(_recv_lines(conn), None)
            if not hello or hello.get("cmd") != "hello":
                conn.close()
                continue
            if hello.get("password") != self.password:
                _send(conn, {"evt": "rejected", "msg": "房间密码错误"})
                conn.close()
                continue
            pub = str(hello.get("pub") or "")
            fp = str(hello.get("fp") or "")
            with self._lock:
                # 满员拒绝（同身份重连不算占名额）
                same = [cid for cid, c in self._clients.items() if c["pub"] == pub]
                if not same and len(self._clients) >= self.max_players:
                    _send(conn, {"evt": "rejected", "msg": "房间已满"})
                    conn.close()
                    continue
                for old_cid in same:
                    old = self._clients.get(old_cid)
                    if old:
                        try:
                            _send(old["sock"], {"evt": "kicked",
                                                "msg": "账号在别处重连，旧连接已断开"})
                            old["sock"].shutdown(socket.SHUT_RDWR)
                            old["sock"].close()
                        except Exception:
                            pass
                        self._clients.pop(old_cid, None)
                cid = self._next_cid
                self._next_cid += 1
                name = self._unique_name(str(hello.get("name") or "玩家"), pub)
                info = {"cid": cid, "sock": conn, "name": name, "pub": pub, "fp": fp,
                        "host": False}  # 房主是开服务的人；所有连进来的客户端都是成员
                self._clients[cid] = info
                # cid=0 固定代表开房间的房主；成员端据此显示完整名单。
                members = [{"cid": 0, "name": self.host_name}]
                members += [{"cid": c["cid"], "name": c["name"]}
                            for c in self._clients.values()]
                room_info = {"port": self.port, "password": self.password,
                             "max_players": self.max_players}
            _send(conn, {"evt": "welcome", "ok": True, "cid": cid, "name": name,
                         "host": False, "room": room_info, "members": members,
                         "ops": self._log[-300:]})
            self._broadcast({"evt": "join", "cid": cid, "name": name}, exclude=cid)
            self.signals.member_joined.emit({"cid": cid, "name": name})
            threading.Thread(target=self._handle, args=(conn, cid, info), daemon=True).start()

    def _handle(self, conn: socket.socket, cid: int, info: dict) -> None:
        try:
            for msg in _recv_lines(conn):
                if msg.get("cmd") == "docs_request":
                    payload = self.docs_payload
                    # 房主可能在开房后又打开 / 关闭地图，每次请求都现取快照。
                    if callable(self.docs_provider):
                        try:
                            payload = self.docs_provider() or payload
                        except Exception:
                            pass
                    _send(conn, {"evt": "docs", "docs": payload})
                    continue
                if msg.get("cmd") == "docs_full":
                    pkt = dict(msg)
                    pkt["evt"] = "docs_full"
                    self._broadcast(pkt, exclude=cid)
                    self.signals.docs_full.emit(pkt)
                    continue
                if msg.get("cmd") == "obj_ops":
                    pkt = dict(msg)
                    pkt["evt"] = "obj_ops"
                    self._broadcast(pkt, exclude=cid)
                    self.signals.obj_ops.emit(pkt)
                    continue
                if msg.get("cmd") == "tile_ops":
                    pkt = dict(msg)
                    pkt["evt"] = "tile_ops"
                    self._broadcast(pkt, exclude=cid)
                    self.signals.tile_ops.emit(pkt)
                    continue
                if msg.get("cmd") == "op" and msg.get("action") == "add":
                    with self._lock:
                        oid = self._next_oid
                        self._next_oid += 1
                    entry = {"id": oid, "author": info["pub"], "name": info["name"],
                             "text": str(msg.get("text") or "")}
                    self._log.append(entry)
                    pkt = dict(entry)
                    pkt["evt"] = "op"
                    self._broadcast(pkt)
                    self.signals.op.emit(pkt)
        except Exception:
            pass
        finally:
            with self._lock:
                self._clients.pop(cid, None)
            self._broadcast({"evt": "left", "cid": cid})
            self.signals.member_left.emit({"cid": cid, "name": info["name"]})

    def kick(self, cid: int) -> None:
        with self._lock:
            c = self._clients.get(cid)
        if c:
            try:
                _send(c["sock"], {"evt": "kicked", "msg": "你被房主移出房间"})
                c["sock"].shutdown(socket.SHUT_RDWR)
            except Exception:
                pass

    def snapshot_latest(self) -> dict:
        return self.snapshot()


class RoomClient(QObject):
    """加入者：连接房间、收发操作。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.signals = RoomSignals(self)
        self._sock: socket.socket | None = None
        self._stop = threading.Event()
        self.info: dict = {}
        self.last_docs: dict = {}

    @property
    def is_connected(self) -> bool:
        return self._sock is not None

    def connect_sync(self, address: str, port: int, password: str,
                     name: str, timeout: float = 5.0) -> tuple[bool, str]:
        """同步握手；返回 (ok, msg)。成功后后台线程继续收消息。"""
        ident = local_identity()
        address, err = normalize_address(address)
        if err:
            return False, f"地址格式不对：{err}"
        try:
            s = socket.create_connection((address, port), timeout=timeout)
            _tune_socket(s)
        except socket.gaierror as e:
            return False, (f"无法解析地址「{address}」：{e}。\n"
                           "请确认填的是房主显示的 IPv6 地址或域名，"
                           "不要带空格、方括号或 http://")
        except (ConnectionRefusedError, TimeoutError, socket.timeout) as e:
            return False, (f"连不上 {address}:{port}：{e}。\n"
                           "检查房主是否已开房间、端口是否一致、防火墙是否放行")
        except UnicodeError as e:
            return False, (f"地址「{address}」含无法识别的字符：{e}。\n"
                           "请填纯英文域名或 IP，不要带中文/全角符号")
        except OSError as e:
            return False, f"连接失败：{e}"
        except Exception as e:
            return False, f"连接失败（{type(e).__name__}）：{e}"
        _send(s, {"cmd": "hello", "name": name or "玩家", "pub": ident["pub"],
                  "fp": ident["fp"], "password": password})
        s.settimeout(timeout)
        welcome = next(_recv_lines(s), None)
        if not welcome or welcome.get("evt") != "welcome" or not welcome.get("ok"):
            msg = (welcome or {}).get("msg", "房间拒绝连接")
            try:
                s.close()
            except Exception:
                pass
            return False, msg
        self._sock = s
        self._stop.clear()
        self.info = welcome
        threading.Thread(target=self._recv_loop, args=(s,), daemon=True).start()
        return True, f"已加入：{welcome.get('name')}"

    def _recv_loop(self, s: socket.socket) -> None:
        try:
            for msg in _recv_lines(s):
                evt = msg.get("evt")
                if evt == "op":
                    self.signals.op.emit(msg)
                elif evt == "tile_ops":
                    self.signals.tile_ops.emit(msg)
                elif evt == "obj_ops":
                    self.signals.obj_ops.emit(msg)
                elif evt == "docs_full":
                    self.signals.docs_full.emit(msg)
                elif evt == "join":
                    self.signals.member_joined.emit(msg)
                elif evt == "left":
                    self.signals.member_left.emit(msg)
                elif evt == "notice":
                    self.signals.notice.emit(msg.get("msg", ""))
                elif evt == "kicked":
                    self.signals.kicked.emit(msg.get("msg", "被房主移出"))
                elif evt == "rejected":
                    self.signals.rejected.emit(msg.get("msg", "被拒绝"))
                elif evt == "docs":
                    self.last_docs = msg.get("docs", {})
        finally:
            if self._sock is s:
                self._sock = None
                if not self._stop.is_set():
                    self.signals.disconnected.emit("与房主的连接已断开")

    def request_docs(self, timeout: float = 20.0) -> dict:
        """向房主请求当前打开的文档，同步等待返回。"""
        if self._sock is None:
            return {}
        self.last_docs = {}
        try:
            _send(self._sock, {"cmd": "docs_request"})
        except Exception:
            return {}
        end = __import__("time").time() + timeout
        while __import__("time").time() < end:
            if self.last_docs:
                return self.last_docs
            __import__("time").sleep(0.02)
        return {}

    def send_docs_full(self, payload: dict) -> None:
        if self._sock is not None:
            try:
                _send(self._sock, {"cmd": "docs_full",
                                   "docs": payload.get("docs", [])})
            except Exception:
                pass

    def send_obj_ops(self, doc: str, layer: str, objects: list) -> None:
        if self._sock is not None:
            try:
                _send(self._sock, {"cmd": "obj_ops", "doc": doc,
                                   "layer": layer, "objects": objects})
            except Exception:
                pass

    def send_tile_ops(self, doc: str, layer: str, changes: list) -> None:
        """把本机瓦片增量发给房主（由房主统一广播）。"""
        if self._sock is not None:
            try:
                _send(self._sock, {"cmd": "tile_ops", "doc": doc, "layer": layer,
                                   "changes": changes})
            except Exception:
                pass

    def send_op(self, text: str) -> None:
        if self._sock is not None:
            try:
                _send(self._sock, {"cmd": "op", "action": "add", "text": text,
                                   "temp": "gui"})
            except Exception:
                pass

    def disconnect(self) -> None:
        self._stop.set()
        if self._sock is not None:
            try:
                self._sock.shutdown(socket.SHUT_RDWR)
                self._sock.close()
            except Exception:
                pass
            self._sock = None
