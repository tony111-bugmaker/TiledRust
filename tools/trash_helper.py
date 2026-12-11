"""把文件/目录移到 Windows 回收站（零依赖，ctypes 调 SHFileOperationW）。

用法：python tools/trash_helper.py <路径1> <路径2> ...
删除前会打印每个目标，确认路径正确后再执行。
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes
from pathlib import Path


class SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("wFunc", wintypes.UINT),
        ("pFrom", wintypes.LPCWSTR),
        ("pTo", wintypes.LPCWSTR),
        ("fFlags", ctypes.c_uint16),
        ("fAnyOperationsAborted", wintypes.BOOL),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", wintypes.LPCWSTR),
    ]


FO_DELETE = 3
FOF_ALLOWUNDO = 0x40          # 移到回收站
FOF_NOCONFIRMATION = 0x10     # 不弹确认框
FOF_SILENT = 0x4              # 不弹进度框
FOF_NOERRORUI = 0x400         # 不弹错误框


def to_recycle_bin(paths: list[Path]) -> tuple[int, bool]:
    # pFrom 必须是双 null 结尾的宽字符串
    joined = "\0".join(str(p.resolve()) for p in paths) + "\0\0"
    op = SHFILEOPSTRUCTW()
    op.hwnd = 0
    op.wFunc = FO_DELETE
    op.pFrom = joined
    op.pTo = None
    op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
    res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return res, bool(op.fAnyOperationsAborted)


if __name__ == "__main__":
    import sys

    targets = [Path(p) for p in sys.argv[1:]]
    if not targets:
        print("用法: python tools/trash_helper.py <路径...>")
        raise SystemExit(1)
    existing = [p for p in targets if p.exists()]
    print(f"准备移到回收站 {len(existing)} 个目标:")
    for p in existing:
        print("  -", p)
    res, aborted = to_recycle_bin(existing)
    print(f"SHFileOperationW 返回码={res} aborted={aborted}")
    still = [p for p in existing if p.exists()]
    print(f"仍存在（删除失败）{len(still)} 个:")
    for p in still:
        print("  !", p)
