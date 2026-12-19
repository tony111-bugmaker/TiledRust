"""瓦片变化上报钩子：让联机同步直接拿到变化格，跳过全量比对。

设计：
* 纯 Python 模块、零依赖，避免 app_state / draw_command 反向依赖 net 造成循环导入。
* 未联机时 sink 为 None，三个写入点只多一次函数调用开销。
* 回调签名 ``fn(layer, index, new_gid)``，由 MainWindow 在进房间时注册。
"""
from __future__ import annotations

from typing import Callable

_sinks: list[Callable] = []


def set_tile_sink(fn: Callable | None, *, replace: bool = False) -> None:
    """注册变化回调。replace=True 时清空其他回调（单窗口正常路径）。"""
    if replace:
        _sinks.clear()
    if fn is not None and fn not in _sinks:
        _sinks.append(fn)


def remove_tile_sink(fn: Callable | None) -> None:
    if fn is not None and fn in _sinks:
        _sinks.remove(fn)


def notify_tile_change(layer, index: int, new_gid: int) -> None:
    for fn in tuple(_sinks):
        try:
            fn(layer, index, new_gid)
        except Exception:
            pass
