# -*- coding: utf-8 -*-
"""
铁锈(Rusted Warfare)模组贴图预处理器 —— 消除「单位串色 / 亮斑水印」类渲染故障。

原理
----
铁锈用 OpenGL + 精灵图集合批渲染。模组单位贴图出现「某单位贴图贴到别的单位上、
还很亮、像水印」通常来自两类可修复的贴图问题：

1) 透明区域残留亮色像素（alpha≈0 但 RGB 很亮）。铁锈给单位画「队伍颜色 / 选中高光」
   用的是加法混合，会把透明区里这些残留亮色越叠越亮 -> 水印式发亮。
2) 精灵之间没留透明边距。图集打包时边缘会采样到隔壁单位的像素 -> 串色。

本工具只做「安全修复」，且默认保守：
- 【默认】给每张图加一圈透明边距（默认 2px）——防止图集打包时采样到隔壁单位像素
  （这正是「某单位贴图贴到别的单位上」的主因），绝对不改动任何显示内容。
- 【可选 --clear-fringe】把 alpha≈0 的亮色像素清零（这些本就不该显示，清掉即消除水印源）。
  但密集的「透明区亮残」往往是特效/粒子的有意加法辉光，工具会自动跳过这类图，
  不会毁掉美术本体。所以清零是显式开关，且带辉光保护。

用法
----
  # 扫描某个模组文件夹，列出风险图并生成 report.json
  python rwmod_texture_fix.py --scan "D:/mods/我的模组/images"

  # 扫描并自动修复（默认只加透明边距，防图集串色，安全不破坏美术）
  python rwmod_texture_fix.py --scan "D:/mods/我的模组/images" --fix --out "D:/mods/我的模组/images_fixed"

  # 若确认某些单位贴图有「透明区残留亮斑」导致水印发亮，再额外开 --clear-fringe
  # （密集辉光/粒子图会被自动跳过，不会毁掉特效）
  python rwmod_texture_fix.py --scan "D:/mods/我的模组/images" --fix --clear-fringe --out "D:/mods/我的模组/images_fixed"

  # 自带合成坏图自测（无需任何素材即可验证逻辑）
  python rwmod_texture_fix.py --selftest
"""

import argparse
import json
import os
import sys
import warnings
from PIL import Image

# Pillow 13 对 Image.getdata() 发出弃用警告（2027 才移除），在 CLI 里静默掉。
warnings.filterwarnings("ignore", message=".*getdata.*")

# ---- 判定阈值 ----
ALPHA_MIN = 8        # alpha 低于此值视为「实际透明」
BRIGHT_MIN = 600     # R+G+B 高于此值视为「亮」（0~765，均值约 200+）
SEMI_MAX = 128       # 半透明上界
PADDING = 2          # 修复时添加的透明边距(px)
OVERSIZE = 1024      # 单边超过此值视为偏大（引擎可能降采样导致 mip 串色）
FRINGE_RATIO = 0.003 # 亮残像素占比超过此值 -> high
CLEAR_RATIO_MAX = 0.3 # 透明区亮残占比 >= 此值视为「有意辉光」，--clear-fringe 时跳过不清零


def _is_pot(n: int) -> bool:
    return n > 0 and (n & (n - 1)) == 0


def analyze_image(path: str) -> dict:
    """分析单张 PNG，返回风险统计。用 getdata() 批量取像素，速度远快于逐点索引。"""
    img = Image.open(path).convert("RGBA")
    w, h = img.size
    data = list(img.getdata())   # (r,g,b,a) 列表（C 层取出，Python 仅遍历）

    fringe = 0          # alpha≈0 但很亮 -> 水印源
    semi_bright = 0     # 半透明且亮 -> 轻微风险
    total_bright_opaque = 0
    for (r, g, b, a) in data:
        s = r + g + b
        if a < ALPHA_MIN:
            if s >= BRIGHT_MIN:
                fringe += 1
            continue
        if a < SEMI_MAX and s >= BRIGHT_MIN:
            semi_bright += 1
            continue
        if a >= SEMI_MAX and s >= BRIGHT_MIN:
            total_bright_opaque += 1

    # 贴边亮像素：用「全图亮不透明 - 内框亮不透明」得到，避免逐坐标判断。
    pad = max(PADDING, 2)
    border_bright = total_bright_opaque
    if w > 2 * pad and h > 2 * pad:
        inner = img.crop((pad, pad, w - pad, h - pad)).getdata()
        inner_bright = sum(1 for (r, g, b, a) in inner
                           if a >= SEMI_MAX and (r + g + b) >= BRIGHT_MIN)
        border_bright = total_bright_opaque - inner_bright

    pot = _is_pot(w) and _is_pot(h)
    oversized = w > OVERSIZE or h > OVERSIZE
    total = w * h
    fringe_ratio = (fringe / total) if total else 0.0

    if fringe > 0 or border_bright > 0:
        severity = "high" if (fringe_ratio > FRINGE_RATIO or border_bright > 20) else "warn"
    elif (not pot) or oversized:
        severity = "warn"
    else:
        severity = "ok"

    return {
        "path": path,
        "w": w,
        "h": h,
        "pot": pot,
        "oversized": oversized,
        "fringe": fringe,
        "semi_bright": semi_bright,
        "border_bright": border_bright,
        "severity": severity,
    }


def fix_image(src: str, dst: str, padding: int = PADDING,
              clear_fringe: bool = False) -> dict:
    """安全修复单张图。

    - 永远加一圈透明边距（防图集串色，绝对安全）。
    - 清零透明区亮残像素（消水印源）仅在 clear_fringe=True 且非「密集辉光」时做：
      透明区亮残占比 >= CLEAR_RATIO_MAX 视为有意辉光（特效/粒子），跳过以免毁掉特效。
    """
    img = Image.open(src).convert("RGBA")
    w, h = img.size
    before = analyze_image(src)
    total = w * h
    ratio = (before["fringe"] / total) if total else 0.0
    do_clear = clear_fringe and ratio < CLEAR_RATIO_MAX
    skipped_glow = clear_fringe and before["fringe"] > 0 and not do_clear

    if do_clear:
        data = list(img.getdata())
        cleared = 0
        out = []
        for (r, g, b, a) in data:
            if a < ALPHA_MIN and (r + g + b) >= BRIGHT_MIN:
                out.append((0, 0, 0, 0))
                cleared += 1
            else:
                out.append((r, g, b, a))
        img.putdata(out)
    else:
        cleared = 0

    if padding > 0:
        canvas = Image.new("RGBA", (w + padding * 2, h + padding * 2), (0, 0, 0, 0))
        canvas.paste(img, (padding, padding))
    else:
        canvas = img

    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)
    canvas.save(dst, "PNG")

    after = analyze_image(dst)
    return {
        "src": src,
        "dst": dst,
        "cleared_fringe": cleared,
        "do_clear": do_clear,
        "skipped_glow": skipped_glow,
        "before_severity": before["severity"],
        "after_severity": after["severity"],
        "before_fringe": before["fringe"],
        "after_fringe": after["fringe"],
        "before_border": before["border_bright"],
        "after_border": after["border_bright"],
    }


def scan_folder(folder: str, recursive: bool = True, fix: bool = False,
                out: str = None, padding: int = PADDING,
                clear_fringe: bool = False) -> list:
    """扫描文件夹（默认递归）下所有 PNG，可选修复。返回结果列表。"""
    results = []
    walker = os.walk(folder) if recursive else [(folder, [],
                                                 [f for f in os.listdir(folder)
                                                  if os.path.isfile(os.path.join(folder, f))])]
    for root, _dirs, files in walker:
        for fn in sorted(files):
            if not fn.lower().endswith(".png"):
                continue
            full = os.path.join(root, fn)
            try:
                info = analyze_image(full)
            except Exception as e:  # noqa: BLE001
                results.append({"path": full, "error": str(e)})
                continue
            if fix:
                out_dir = out or os.path.join(folder, "images_fixed")
                rel = os.path.relpath(full, folder)
                dst = os.path.join(out_dir, rel)
                fx = fix_image(full, dst, padding, clear_fringe=clear_fringe)
                info["fixed"] = fx
            results.append(info)
    return results


def _print_report(results: list) -> None:
    print("\n=== 扫描结果 ===")
    print(f"{'严重度':<6}{'尺寸':<12}{'fringe':<8}{'border':<8} 文件")
    flagged = 0
    for r in results:
        if "error" in r:
            print(f"ERROR  -  {r['path']}  ({r['error']})")
            continue
        if r["severity"] != "ok":
            flagged += 1
        size = f"{r['w']}x{r['h']}"
        pot = "" if r["pot"] else " NPOT"
        over = " 偏大" if r["oversized"] else ""
        extra = (pot + over).strip()
        tag = f"  [{extra}]" if extra else ""
        fixinfo = ""
        if r.get("fixed"):
            f = r["fixed"]
            if f.get("skipped_glow"):
                fixinfo = f"  -> 仅加边距(辉光图跳过清残, {f['before_severity']}->{f['after_severity']})"
            elif f.get("do_clear"):
                fixinfo = f"  -> 加边距+清{f['cleared_fringe']}亮残({f['before_severity']}->{f['after_severity']})"
            else:
                fixinfo = f"  -> 仅加边距({f['before_severity']}->{f['after_severity']})"
        print(f"{r['severity']:<6}{size:<12}{r['fringe']:<8}{r['border_bright']:<8} "
              f"{r['path']}{tag}{fixinfo}")
    print(f"\n共 {len(results)} 张，风险图 {flagged} 张。")


def _selftest() -> int:
    """用合成坏图验证 analyze + fix 逻辑，无需任何素材。"""
    print("[selftest] 生成合成坏图 ...")
    w = h = 70  # 非 2 的幂，触发 NPOT 警告
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    px = img.load()
    # 不透明灰色单位主体
    for y in range(16, 54):
        for x in range(16, 54):
            px[x, y] = (120, 120, 120, 255)
    # 透明区残留亮色像素（水印源）—— alpha≈0 但纯白
    for (x, y) in [(10, 10), (11, 10), (10, 11), (12, 13), (9, 12)]:
        px[x, y] = (255, 255, 255, 3)
    # 贴边的亮且不透明像素（图集串色源）：放在第 0 行，确保落在左/上边缘 2px 内
    for x in range(0, 3):
        px[x, 0] = (255, 255, 200, 255)
    bad = os.path.join("tools", "_selftest_bad.png")
    img.save(bad, "PNG")

    info = analyze_image(bad)
    assert info["pot"] is False, "NPOT 应被判定为警告"
    assert info["fringe"] == 5, f"应检出 5 个亮残像素, 实得 {info['fringe']}"
    assert info["border_bright"] == 3, f"应检出 3 个贴边亮像素, 实得 {info['border_bright']}"
    assert info["severity"] in ("high", "warn"), info["severity"]
    print(f"  [ok] 分析正确: fringe={info['fringe']}, border={info['border_bright']}, "
          f"pot={info['pot']}, sev={info['severity']}")

    fixed = os.path.join("tools", "_selftest_fixed.png")
    fx = fix_image(bad, fixed, padding=2, clear_fringe=True)
    assert fx["cleared_fringe"] == 5, f"应清零 5 个亮残像素, 实得 {fx['cleared_fringe']}"
    assert fx["do_clear"] is True, "稀疏亮残应被判定为可清零"
    # 修复后尺寸应增加 2*padding
    fim = Image.open(fixed)
    assert fim.size == (w + 4, h + 4), f"修复后尺寸应 {w+4}x{h+4}, 实得 {fim.size}"
    # 原图未被破坏
    orig = Image.open(bad).load()
    assert orig[10, 10] == (255, 255, 255, 3), "原图不应被改动"
    # 修复后该透明区亮残应为 0（在加边前的原区域内）
    fpx = fim.load()
    # 原图区域 (10+2, 10+2)
    assert fpx[12, 12] == (0, 0, 0, 0), f"亮残应被清零, 实得 {fpx[12,12]}"
    print(f"  [ok] 修复正确(--clear-fringe): 清零{fx['cleared_fringe']}个亮残, 尺寸 {fim.size}, "
          f"原图未改动({orig[10,10]})")

    # 默认模式（不开 clear_fringe）应只加边距、不清零，且密集辉光会被跳过
    fixed2 = os.path.join("tools", "_selftest_fixed2.png")
    fx2 = fix_image(bad, fixed2, padding=2)  # clear_fringe 默认 False
    assert fx2["cleared_fringe"] == 0, "默认不应清零"
    assert fx2["after_border"] == 0, "加边距后贴边亮像素应为 0"
    os.remove(fixed2)
    print(f"  [ok] 默认模式: 只加边距不清零(安全), 贴边亮像素 {fx2['before_border']}->{fx2['after_border']}")

    os.remove(bad)
    os.remove(fixed)
    print("[selftest] 全部通过 ✅")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="铁锈模组贴图预处理器（消串色/亮斑）")
    p.add_argument("--scan", help="要扫描的模组图片文件夹")
    p.add_argument("--fix", action="store_true", help="扫描的同时自动修复（默认只加透明边距，安全）")
    p.add_argument("--clear-fringe", action="store_true",
                   help="额外清零透明区里的亮残像素（消水印源）。密集辉光图会自动跳过以免毁特效")
    p.add_argument("--out", help="修复输出目录（默认 <扫描目录>/images_fixed）")
    p.add_argument("--no-recursive", action="store_true", help="不递归子目录")
    p.add_argument("--padding", type=int, default=PADDING, help=f"修复加的透明边距(px), 默认 {PADDING}")
    p.add_argument("--report", help="把扫描结果写成 JSON 的路径")
    p.add_argument("--selftest", action="store_true", help="运行合成坏图自测")
    args = p.parse_args(argv)

    if args.selftest:
        return _selftest()
    if not args.scan:
        p.print_help()
        return 1

    results = scan_folder(args.scan, recursive=not args.no_recursive,
                          fix=args.fix, out=args.out, padding=args.padding,
                          clear_fringe=args.clear_fringe)
    _print_report(results)
    if args.report:
        with open(args.report, "w", encoding="utf-8") as f:
            json.dump(results, f, ensure_ascii=False, indent=2)
        print(f"报告已写入 {args.report}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
