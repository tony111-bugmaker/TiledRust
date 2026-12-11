"""瓦片填充性能基准：算法 / 批量写入 / 可选下游刷新耗时。

纯标准库，不新增依赖。用法（在仓库根目录）：

    .venv/Scripts/python.exe -B tools/bench_fill.py
    .venv/Scripts/python.exe -B tools/bench_fill.py --sizes 200x200,500x500 \
        --cases same,checker,ring --repeat 5 --downstream

说明：
- ``algo`` 调 FillTool.fill_region 本体（含 match_key/mask 默认参数）；
- ``write`` 用等价的批量写入循环（changes + bounds + pending），不进 Qt；
- ``refresh`` 只统计回调次数 / 批大小；``--downstream`` 时额外对比
  TileLayerItem.invalidate_cells 与 invalidate_all 的实际耗时；
- 输出的中位耗时用于判断是否需要扫描线优化（交互预算约 50ms）。
"""
from __future__ import annotations

import argparse
import os
import statistics
import sys
import time
from types import SimpleNamespace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rwmap.document.layer import TileLayer  # noqa: E402
from rwmap.tools.fill_tool import FillTool  # noqa: E402


def make_layer(width: int, height: int, case: str) -> TileLayer:
    if case == "same":
        cells = [1] * (width * height)
    elif case == "checker":
        cells = [(1 if (r + c) % 2 else 2)
                 for r in range(height) for c in range(width)]
    elif case == "ring":
        # 中心一块 2，外围全是 1：填充区域接近环形，外接矩形几乎整图。
        cx, cy = width // 2, height // 2
        cells = [2 if (abs(c - cx) < width // 6 and abs(r - cy) < height // 6)
                 else 1
                 for r in range(height) for c in range(width)]
    else:
        raise ValueError(f"unknown case: {case}")
    return TileLayer(width=width, height=height, name="G",
                     cells=cells, readonly=False)


def bench_write(layer: TileLayer, cells: list, repeats: int) -> float:
    """批量写入等价循环：changes / bounds / pending，不触发 Qt 刷新。"""
    times = []
    for _ in range(repeats):
        work = layer.cells[:]       # 每次从干净副本开始
        changes = {}
        bounds = [10**9, 10**9, -10**9, -10**9]
        pending = []
        width = layer.width
        t0 = time.perf_counter()
        for col, row, new in cells:
            idx = row * width + col
            value = int(new) & 0xFFFFFFFF
            old = work[idx]
            if old == value:
                continue
            changes[idx] = (old, value)
            work[idx] = value
            if col < bounds[0]:
                bounds[0] = col
            if row < bounds[1]:
                bounds[1] = row
            if col > bounds[2]:
                bounds[2] = col
            if row > bounds[3]:
                bounds[3] = row
            pending.append((col, row))
        times.append((time.perf_counter() - t0) * 1000)
    return statistics.median(times)


def bench_downstream(layer: TileLayer, cells: list) -> str:
    """可选：真实瓦片缓存的局部失效 vs 整层失效耗时（抽样 5000 格）。"""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from unittest import mock
    from PySide6.QtGui import QColor, QPixmap
    from PySide6.QtWidgets import QApplication
    from rwmap.view.tile_layer_item import TileLayerItem

    app = QApplication.instance() or QApplication([])
    pix = QPixmap(20, 20)
    pix.fill(QColor(120, 150, 110))

    class _Doc:
        width = layer.width
        height = layer.height
        tile_w = 20
        tile_h = 20
        resolver = None

        def local_tile(self, raw):
            return (object(), raw)

    sample = [(c, r) for c, r, _ in cells[:5000]]
    with mock.patch("rwmap.view.tile_layer_item.get_pixmap", return_value=pix):
        item = TileLayerItem(layer, _Doc())
        item._build_mini(1.0)
        t0 = time.perf_counter()
        item.invalidate_cells(sample)
        local_ms = (time.perf_counter() - t0) * 1000
        t0 = time.perf_counter()
        item.invalidate_all()
        all_ms = (time.perf_counter() - t0) * 1000
    return f"local({len(sample)})={local_ms:.1f}ms all={all_ms:.1f}ms"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", default="200x200,500x500")
    parser.add_argument("--cases", default="same,ring")
    parser.add_argument("--repeat", type=int, default=3)
    parser.add_argument("--downstream", action="store_true")
    args = parser.parse_args(argv)

    sizes = [tuple(int(x) for x in s.split("x"))
             for s in args.sizes.split(",")]
    cases = args.cases.split(",")
    tool = FillTool()
    state = SimpleNamespace(brush_gid=9)

    print(f"{'size':>10}  {'case':<8}  {'cells':>7}  "
          f"{'algo(ms)':>9}  {'write(ms)':>9}  {'total(ms)':>9}"
          + ("  downstream" if args.downstream else ""))
    print("-" * (70 if args.downstream else 58))
    worst = 0.0
    for w, h in sizes:
        for case in cases:
            layer = make_layer(w, h, case)
            col, row = (0, 0) if case != "checker" else (0, 1)
            times = []
            out = None
            for _ in range(args.repeat):
                t0 = time.perf_counter()
                out = tool.fill_region(state, layer, col, row)
                times.append((time.perf_counter() - t0) * 1000)
            if not out:
                print(f"{w}x{h:<5}  {case:<8}  {'0':>7}  (起点同色，跳过)")
                continue
            algo_ms = statistics.median(times)
            write_ms = bench_write(layer, out, args.repeat)
            total_ms = algo_ms + write_ms
            worst = max(worst, total_ms)
            line = (f"{w}x{h:<5}  {case:<8}  {len(out):>7}  "
                    f"{algo_ms:>9.1f}  {write_ms:>9.1f}  {total_ms:>9.1f}")
            if args.downstream:
                line += "  " + bench_downstream(layer, out)
            print(line)
    print("-" * (70 if args.downstream else 58))
    if worst > 50:
        verdict = ("大图超出交互预算；A2 扫描线已实测（比 DFS 慢 15~25%）故不采用；"
                   "进一步压缩只能靠 A3 Cython，但新依赖与打包改动暂缓")
    else:
        verdict = "已在交互预算内"
    print(f"最慢全流程：{worst:.1f}ms → {verdict}（门槛 50ms）")


if __name__ == "__main__":
    main()
