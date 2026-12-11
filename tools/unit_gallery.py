"""把游戏本体的单位定义 + 贴图 + 中文翻译翻成一个可离线翻阅的单文件图鉴。

只读取游戏目录，不修改任何游戏文件。产物写到编辑器项目 logs/ 下：
    logs/单位贴图图鉴.html

用法：
    .venv\\Scripts\\python.exe tools\\unit_gallery.py
    .venv\\Scripts\\python.exe tools\\unit_gallery.py "<游戏目录1.15>"
"""
from __future__ import annotations

import base64
import html
import io
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

from PIL import Image

from unit_compose import compose, load_frame, resolve_image

DEFAULT_GAME_ROOT = Path(r"<游戏目录1.15>")
PROJECT_ROOT = Path(__file__).resolve().parent.parent
OUTPUT = PROJECT_ROOT / "logs" / "单位贴图图鉴.html"

# 目录名 -> 中文分类（游戏资源目录本身就是英文名，翻一下更好翻）
CATEGORY_ZH = {
    "tanks": "坦克装甲", "turrets": "防御炮塔", "mechs_small": "机甲·小型",
    "mechs_large": "机甲·大型", "mech_factory": "机甲工厂", "mech_engineer": "机甲工程",
    "classic_bugs": "虫族", "bug_base": "虫族基地", "bug_melee": "虫族近战",
    "nukes": "核武器", "resource_deposits": "资源矿点", "miscellaneous": "杂项",
    "shared": "共用资源", "helicopter": "直升机", "interceptor": "截击机",
    "bomber": "轰炸机", "heavy_battleship": "重型舰艇", "heavy_sub": "潜艇",
    "laboratory": "实验室", "outpost": "前哨站", "extractor": "采集器",
    "fabricator": "制造厂", "scout": "侦察单位", "spy_drone": "间谍无人机",
}


def cat_zh(name: str) -> str:
    return CATEGORY_ZH.get(name, name)


def parse_properties(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        key, value = s.split("=", 1)
        out[key.strip()] = value.strip()
    return out


def parse_ini(text: str) -> tuple[dict[str, str], dict[str, str]]:
    core: dict[str, str] = {}
    graphics: dict[str, str] = {}
    section = ""
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            section = s[1:-1].strip().lower()
            continue
        if ":" not in line or s.startswith("#"):
            continue
        key, value = line.split(":", 1)
        key = key.strip().lower()
        value = value.split("#", 1)[0].strip()
        if not value or value.upper() == "NONE":
            continue
        if section == "core":
            core.setdefault(key, value)
        elif section == "graphics":
            graphics.setdefault(key, value)
    return core, graphics


def find_image(ini: Path, image: str, units_root: Path) -> Path | None:
    if ":" in image:                      # SHARED:blk.png
        image = image.split(":", 1)[1]
        candidates = [units_root / "shared" / Path(image).name]
    else:
        candidates = [ini.parent / image, units_root / "shared" / Path(image).name]
    for p in candidates:
        if p.is_file():
            return p
    return None


def to_b64(img: Image.Image, max_w: int = 200, max_h: int = 200) -> str:
    img = img.copy()
    img.thumbnail((max_w, max_h), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def first_frame(path: Path, frames: int) -> tuple[Image.Image, Image.Image] | None:
    try:
        with Image.open(path) as raw:
            strip = raw.convert("RGBA")
    except OSError:
        return None
    fw = max(1, strip.width // max(1, frames))
    frame = strip.crop((0, 0, fw, strip.height))
    return frame, strip


def build(gui_root: Path) -> list[dict]:
    units_root = gui_root / "assets" / "units"
    if not units_root.is_dir():
        raise SystemExit(f"找不到单位目录：{units_root}")

    lang = parse_properties(gui_root / "assets" / "translations" / "Strings_zh_cn.properties")
    english = parse_properties(gui_root / "assets" / "translations" / "Strings.properties")

    grouped: dict[str, dict] = {}
    for ini in sorted(units_root.rglob("*.ini")):
        try:
            text = ini.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        core, gfx = parse_ini(text)
        if not core or str(core.get("dont_load", "")).lower() in {"true", "1"}:
            continue     # copyFrom 用的纯模板（name: NULL）不是真单位
        raw_name = core.get("name", "")
        effective = core.get("overrideandreplace") or raw_name
        if not effective:
            continue

        key = effective
        rec = grouped.setdefault(key, {
            "name": key,
            "aliases": [],
            "category": ini.parent.name,
            "categories": set(),
            "sources": [],
            "props": {},
            "localeKey": "",
            "zh": "",
            "zhDesc": "",
            "en": "",
            "image": "",
            "frames": 1,
            "thumb": "",
            "strip": "",
            "hasImage": False,
            "composed": "",
            "parts": [],
            "multi": False,
        })
        if raw_name and raw_name not in rec["aliases"]:
            rec["aliases"].append(raw_name)
        rec["categories"].add(ini.parent.name)
        rec["sources"].append(str(ini.relative_to(gui_root)).replace("\\", "/"))
        for k in ("class", "price", "maxhp", "techlevel", "buildspeed", "radius",
                  "mass", "isbio", "isbuilding", "isunit", "canattack", "speed"):
            if k in core and k not in rec["props"]:
                rec["props"][k] = core[k]
        lk = core.get("displaylocalekey", "")
        if lk and not rec["localeKey"]:
            rec["localeKey"] = lk

        # 优先取主版本（不带 c_ 前缀）的中文名和贴图
        is_main = not raw_name.startswith("c_")
        if is_main or not rec["zh"]:
            rec["zh"] = (lang.get(f"units.{lk}.name") or lang.get(f"units.{effective}.name")
                         or lang.get(f"units.{raw_name}.name") or "")
            rec["zhDesc"] = (lang.get(f"units.{lk}.description")
                             or lang.get(f"units.{effective}.description")
                             or lang.get(f"units.{raw_name}.description") or "")
            rec["en"] = (english.get(f"units.{lk}.name")
                         or english.get(f"units.{effective}.name") or "")
            rec["category"] = ini.parent.name
            rec["frames"] = int(gfx.get("total_frames", "1") or 1)
            img_path = find_image(ini, gfx.get("image", ""), units_root)
            if img_path:
                rec["image"] = str(img_path.relative_to(gui_root)).replace("\\", "/")
                pair = first_frame(img_path, rec["frames"])
                if pair:
                    frame, strip = pair
                    rec["thumb"] = to_b64(frame, 120, 120)
                    rec["strip"] = to_b64(strip, 220, 90)
                    rec["hasImage"] = True

            # 多部件单位：按 ini 里的坐标把 body / leg / foot / turret 拼起来
            if is_main:
                try:
                    composed, parts = compose(ini, gui_root)
                except Exception:
                    composed, parts = None, []
                if composed is not None and len(parts) > 1:
                    rec["composed"] = to_b64(composed, 220, 220)
                    agg: dict[str, dict] = {}
                    for p in parts:
                        k = p["name"]
                        if k in agg:
                            agg[k]["count"] += 1
                        else:
                            agg[k] = dict(p, count=1)
                    for p in agg.values():
                        im = load_frame(resolve_image(p["name"], ini, gui_root))
                        p["thumb"] = to_b64(im, 42, 42) if im else ""
                    rec["parts"] = list(agg.values())
                    rec["multi"] = True

    result = []
    for rec in grouped.values():
        rec["categories"] = sorted(rec["categories"])
        rec["categoryZh"] = [cat_zh(c) for c in rec["categories"]]
        rec["catLabel"] = cat_zh(rec["category"])
        result.append(rec)
    result.sort(key=lambda r: (r["zh"] or r["name"]).lower())
    return result


def render(units: list[dict], gui_root: Path, image_count: int) -> str:
    data = json.dumps(units, ensure_ascii=False, separators=(",", ":"))
    cats: dict[str, int] = defaultdict(int)
    for u in units:
        for c in u["categories"]:
            cats[c] += 1
    chips = "".join(
        f'<button class="chip" data-cat="{html.escape(c)}">{html.escape(cat_zh(c))}<span>{n}</span></button>'
        for c, n in sorted(cats.items(), key=lambda kv: -kv[1]))
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>铁锈战争 · 单位 / 贴图图鉴</title>
<style>
:root{{--bg:#1b1e23;--panel:#232830;--card:#262c35;--line:#353d49;--ink:#e8ebf0;--dim:#98a2b1;--accent:#4a9eff;}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);font:13px/1.5 "Microsoft YaHei",system-ui,sans-serif}}
header{{position:sticky;top:0;z-index:5;background:rgba(27,30,35,.96);backdrop-filter:blur(8px);border-bottom:1px solid var(--line);padding:14px 22px 12px}}
h1{{margin:0 0 2px;font-size:18px;font-weight:600;letter-spacing:.5px}}
.sub{{color:var(--dim);font-size:12px;margin-bottom:12px}}
.tools{{display:flex;gap:10px;flex-wrap:wrap;align-items:center}}
input[type=search]{{flex:1;min-width:220px;max-width:420px;background:var(--panel);border:1px solid var(--line);border-radius:7px;color:var(--ink);padding:8px 12px;font-size:13px;outline:none}}
input[type=search]:focus{{border-color:var(--accent)}}
label.chk{{color:var(--dim);display:flex;align-items:center;gap:5px;cursor:pointer;white-space:nowrap}}
.chips{{display:flex;gap:6px;flex-wrap:wrap;margin-top:10px}}
.chip{{background:var(--panel);border:1px solid var(--line);color:var(--dim);border-radius:20px;padding:4px 11px;font-size:11px;cursor:pointer;transition:.15s}}
.chip:hover{{border-color:var(--accent);color:var(--ink)}}
.chip.on{{background:var(--accent);border-color:var(--accent);color:#fff}}
.chip span{{opacity:.65;margin-left:5px}}
main{{padding:18px 22px 60px}}
#count{{color:var(--dim);font-size:12px;margin-bottom:12px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(166px,1fr));gap:12px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:9px;padding:10px;cursor:pointer;transition:.15s;overflow:hidden}}
.card:hover{{border-color:var(--accent);transform:translateY(-2px)}}
.thumb{{height:78px;display:flex;align-items:center;justify-content:center;background:
 linear-gradient(45deg,#1f242b 25%,transparent 25%,transparent 75%,#1f242b 75%),
 linear-gradient(45deg,#1f242b 25%,#2a3038 25%,#2a3038 75%,#2a3038 75%);
 background-size:14px 14px;background-position:0 0,7px 7px;border-radius:5px;margin-bottom:8px}}
.thumb img{{max-width:72px;max-height:72px;image-rendering:pixelated}}
.zh{{font-size:13px;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.raw{{font:11px Consolas,monospace;color:var(--dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;margin-top:2px}}
.tag{{display:inline-block;margin-top:7px;font-size:10px;color:var(--dim);background:#1d2228;border:1px solid var(--line);border-radius:4px;padding:1px 6px}}
.tag.multi{{color:#7fc0ff;border-color:#3f77b8;margin-left:4px}}
.parts{{display:grid;grid-template-columns:repeat(auto-fill,minmax(86px,1fr));gap:8px;margin:0 0 16px}}
.part{{background:#1d2228;border:1px solid var(--line);border-radius:7px;padding:7px;text-align:center;min-width:0}}
.part img{{max-width:42px;max-height:42px;image-rendering:pixelated}}
.part b{{display:block;font-size:10px;color:var(--accent);font-weight:600;margin-top:4px}}
.part code{{display:block;font:9px Consolas,monospace;color:var(--dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.empty{{color:var(--dim);padding:40px;text-align:center}}
#mask{{position:fixed;inset:0;background:rgba(0,0,0,.62);display:none;z-index:20}}
#dlg{{position:fixed;top:50%;left:50%;transform:translate(-50%,-50%);width:min(560px,92vw);max-height:86vh;overflow:auto;background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:20px 22px;display:none;z-index:21;box-shadow:0 18px 60px rgba(0,0,0,.55)}}
#dlg h2{{margin:0 0 2px;font-size:18px}}
#dlg .raw{{font-size:12px;margin-bottom:14px}}
.big{{display:flex;gap:16px;align-items:flex-start;background:#1d2228;border:1px solid var(--line);border-radius:8px;padding:12px;margin-bottom:14px}}
.big img{{image-rendering:pixelated;max-width:150px;max-height:150px}}
.stripbox{{flex:1;min-width:0}}
.stripbox b{{display:block;font-size:11px;color:var(--dim);margin-bottom:6px}}
.stripbox img{{max-width:100%;image-rendering:pixelated;background:#181c21;border-radius:4px}}
.desc{{color:#c7cfda;margin:0 0 14px}}
table{{width:100%;border-collapse:collapse;font-size:12px}}
td{{padding:5px 8px;border-bottom:1px solid var(--line);vertical-align:top}}
td:first-child{{color:var(--dim);width:120px;font-family:Consolas,monospace}}
.path{{font:11px Consolas,monospace;color:var(--dim);word-break:break-all}}
.close{{float:right;background:transparent;border:1px solid var(--line);color:var(--dim);border-radius:6px;width:28px;height:28px;cursor:pointer}}
.close:hover{{color:#fff;border-color:var(--accent)}}
.nav{{display:flex;gap:8px;margin-top:16px}}
.nav button{{flex:1;background:var(--card);border:1px solid var(--line);color:var(--ink);border-radius:6px;padding:7px;cursor:pointer}}
.nav button:hover{{border-color:var(--accent)}}
</style>
</head>
<body>
<header>
  <h1>铁锈战争 · 单位 / 贴图图鉴</h1>
  <div class="sub">{html.escape(str(gui_root))} · {len(units)} 个单位定义 · {image_count} 张贴图 · {sum(1 for u in units if u["multi"])} 个多部件拼接 · 简体中文翻译</div>
  <div class="tools">
    <input id="q" type="search" placeholder="搜索中文名 / 内部名 / 描述，例如：重型坦克、tank、电击">
    <label class="chk"><input id="onlyzh" type="checkbox">仅有中文名</label>
    <label class="chk"><input id="onlyimg" type="checkbox">仅有贴图</label>
  </div>
  <div class="chips" id="chips"><button class="chip on" data-cat="">全部<span>{len(units)}</span></button><button class="chip" data-cat="__multi__">多部件拼接<span>{sum(1 for u in units if u["multi"])}</span></button>{chips}</div>
</header>
<main>
  <div id="count"></div>
  <div class="grid" id="grid"></div>
</main>
<div id="mask"></div>
<div id="dlg"></div>
<script>
const UNITS={data};
const grid=document.getElementById('grid'),countEl=document.getElementById('count');
let shown=[],cat='',idx=-1;
function esc(s){{return String(s||'').replace(/[&<>"]/g,c=>({{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}}[c]))}}
function draw(){{
 const q=document.getElementById('q').value.trim().toLowerCase();
 const onlyZh=document.getElementById('onlyzh').checked;
 const onlyImg=document.getElementById('onlyimg').checked;
 shown=UNITS.filter(u=>{{
   if(cat==='__multi__'){{if(!u.multi)return false}}else if(cat&&!u.categories.includes(cat))return false;
   if(onlyZh&&!u.zh)return false;
   if(onlyImg&&!u.hasImage)return false;
   if(q){{const t=[u.zh,u.name,u.en,u.zhDesc,(u.aliases||[]).join(' '),(u.categories||[]).join(' '),(u.parts||[]).map(p=>p.name).join(' ')].join(' ').toLowerCase();if(!t.includes(q))return false}}
   return true;
 }});
 countEl.textContent='显示 '+shown.length+' / '+UNITS.length+' 个单位';
 grid.innerHTML=shown.length?shown.map((u,i)=>`<div class="card" data-i="${{i}}">
   <div class="thumb">${{(u.composed||u.thumb)?`<img src="${{u.composed||u.thumb}}" alt="">`:'<span style="color:#65707e">无贴图</span>'}}</div>
   <div class="zh">${{esc(u.zh||u.name)}}</div>
   <div class="raw">${{esc(u.name)}}</div>
   <span class="tag">${{esc(u.catLabel||u.category)}}</span>${{u.multi?`<span class="tag multi">拼×${{u.parts.length}}</span>`:''}}</div>`).join(''):'<div class="empty">没有匹配的单位</div>';
}}
function detail(i){{
 idx=i;const u=shown[i];if(!u)return;
 const props=Object.entries(u.props||{{}}).map(([k,v])=>`<tr><td>${{esc(k)}}</td><td>${{esc(v)}}</td></tr>`).join('');
 document.getElementById('dlg').innerHTML=`<button class="close" onclick="closeDlg()">×</button>
  <h2>${{esc(u.zh||u.name)}}</h2><div class="raw">${{esc(u.name)}}${{u.en?' · '+esc(u.en):''}}${{u.aliases.length>1?' · 别名 '+esc(u.aliases.join(', ')):''}}</div>
  <div class="big"><div>${{u.composed?`<img src="${{u.composed}}">`:u.thumb?`<img src="${{u.thumb}}">`:''}}</div>
    <div class="stripbox"><b>${{u.multi?'多图拼接预览（按 ini 坐标近似）':'贴图精灵条 · '+u.frames+' 帧'}}</b>
      ${{u.strip?`<img src="${{u.strip}}">`:'<span style="color:#65707e">无</span>'}}
      ${{u.multi?`<div style="font-size:11px;color:var(--dim);margin-top:6px">共 ${{u.parts.length}} 种部件图片，按 ini 坐标拼成静止姿态；游戏里腿会随移动摆动。</div>`:''}}
    </div></div>
  ${{u.multi?`<div class="parts">${{u.parts.map(p=>`<div class="part">${{p.thumb?`<img src="${{p.thumb}}">`:''}}<b>${{esc(p.kind)}}${{p.count>1?' ×'+p.count:''}}</b><code title="${{esc(p.name)}}">${{esc(p.name)}}</code></div>`).join('')}}</div>`:''}}
  ${{u.zhDesc?`<p class="desc">${{esc(u.zhDesc).replace(/\\[\\[|\\]\\]/g,'')}}</p>`:''}}
  <table>${{props}}<tr><td>分类</td><td>${{esc((u.catZh||u.categories).join(' / '))}}</td></tr>
  <tr><td>本地化键</td><td>${{esc(u.localeKey||'-')}}</td></tr>
  <tr><td>贴图</td><td class="path">${{esc(u.image||'-')}}</td></tr>
  <tr><td>定义文件</td><td class="path">${{u.sources.map(esc).join('<br>')}}</td></tr></table>
  <div class="nav"><button onclick="detail(${{i-1}})">← 上一个</button><button onclick="detail(${{i+1}})">下一个 →</button></div>`;
 document.getElementById('dlg').style.display='block';document.getElementById('mask').style.display='block';
}}
function closeDlg(){{document.getElementById('dlg').style.display='none';document.getElementById('mask').style.display='none';}}
grid.addEventListener('click',e=>{{const c=e.target.closest('.card');if(c)detail(+c.dataset.i)}});
document.getElementById('mask').onclick=closeDlg;
document.getElementById('q').oninput=draw;
document.getElementById('onlyzh').onchange=draw;
document.getElementById('onlyimg').onchange=draw;
document.getElementById('chips').addEventListener('click',e=>{{
 const b=e.target.closest('.chip');if(!b)return;cat=b.dataset.cat;
 document.querySelectorAll('.chip').forEach(x=>x.classList.toggle('on',x===b));draw();
}});
document.addEventListener('keydown',e=>{{
 if(e.key==='Escape')closeDlg();
 if(idx>=0&&e.key==='ArrowLeft'&&idx>0)detail(idx-1);
 if(idx>=0&&e.key==='ArrowRight'&&idx<shown.length-1)detail(idx+1);
}});
draw();
</script>
</body>
</html>"""


def main() -> None:
    gui_root = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_GAME_ROOT
    units = build(gui_root)
    image_count = len(list((gui_root / "assets" / "units").rglob("*.png")))
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(render(units, gui_root, image_count), encoding="utf-8")
    zh = sum(1 for u in units if u["zh"])
    img = sum(1 for u in units if u["hasImage"])
    print(f"{OUTPUT}\n单位 {len(units)} 个（中文名 {zh}，贴图 {img}），游戏贴图 {image_count} 张")


if __name__ == "__main__":
    main()
