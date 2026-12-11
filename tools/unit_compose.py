"""兼容入口：拼装引擎已搬进软件源码 rwmap/rw/unit_compose.py。

离线图鉴工具（tools/unit_gallery.py）与编辑器共用同一份实现，
不要再在这里维护第二份拼装规则。
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rwmap.rw.unit_compose import (  # noqa: E402,F401
    compose,
    load_frame,
    load_sections,
    main,
    num,
    parse_sections,
    resolve_image,
)

if __name__ == "__main__":
    main()
