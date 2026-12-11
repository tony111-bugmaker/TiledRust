"""清理项目里没用的图片和调试产物，移到回收站（可恢复）。

保留策略（确保不影响后续开发）：
- 音乐修复器相关：ffmpeg.exe / fix_rwmod_*.py / rwmod_fix_core.py /
  模组音乐修复器.spec / dist/ exe / 修复后的 .rwmod —— 一律不碰。
- 地图编辑器源码 rwmap/、配置 config/、文档 docs/ —— 不碰。
- examples/ 里 README 和文档引用的 3 张图保留（软件UI色卡 / 选中框缩放箭头 /
  工具栏_合并选择与油漆桶）；make_*.py 和 *.tmx 是示例脚本/地图，保留。
- logs/ 目录本身保留（有探针用 open("logs/...") 却没 mkdir），只清空里面的文件。

清理目标：
1. 根目录散图（无引用的 rwmap_tile_cats_*.png / tiled_shot.png）
2. examples/ 里的验收截图（探针需要时会重新生成）
3. logs/ 里的测试日志和调试探针图（保留目录结构）
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from trash_helper import to_recycle_bin  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

# examples 里被 README.md / docs 引用、必须保留的图片
KEEP_EXAMPLES = {
    "软件UI色卡.png",
    "选中框缩放箭头.png",
    "工具栏_合并选择与油漆桶.png",
}

targets: list[Path] = []

# 1. 根目录散图（明确无引用）
for name in ("rwmap_tile_cats_other.png", "rwmap_tile_cats_terrain.png", "tiled_shot.png"):
    p = ROOT / name
    if p.exists():
        targets.append(p)

# 2. examples 里的图片（保留被文档引用的）
for p in sorted((ROOT / "examples").iterdir()):
    if p.is_file() and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}:
        if p.name not in KEEP_EXAMPLES:
            targets.append(p)

# 3. logs 里的所有文件（保留目录及子目录结构）
for p in sorted((ROOT / "logs").rglob("*")):
    if p.is_file():
        targets.append(p)

print(f"共 {len(targets)} 个目标移到回收站")
for p in targets:
    print("  -", p.relative_to(ROOT))

# 分批，每批 100 个，避免命令行/结构体过长
BATCH = 100
total_failed = 0
for i in range(0, len(targets), BATCH):
    batch = targets[i : i + BATCH]
    res, aborted = to_recycle_bin(batch)
    failed = [p for p in batch if p.exists()]
    total_failed += len(failed)
    print(f"批次 {i // BATCH + 1}: {len(batch)} 个, 返回码={res}, 失败={len(failed)}")
    for p in failed:
        print("   !", p.relative_to(ROOT))

print(f"\n完成：失败 {total_failed} 个；logs 目录已保留")
