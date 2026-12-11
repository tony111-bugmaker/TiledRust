"""铁锈地图编辑器桌面版 logo。

构成：Tiled 风格 T 字（5 格纯色 + 描边），建造者真图叠在 T 字左下部。
画布 = T 字外接矩形（正方形 116x116），建造者约 1.5 格大且完整显示。
透明底、无文字。

配色：软件蓝 #2f6fb5（rwmap/theme.py 强调蓝 #0078d4 压暗适配）
建造者素材：铁锈百科 builder.png（95x80 透明底像素图，绿色队伍条纹）。
"""
from PIL import Image, ImageDraw
from pathlib import Path
import base64
import math

OUT = Path(r"<项目目录>\logo")
OUT.mkdir(parents=True, exist_ok=True)
BUILDER_SRC = Path(
    r"<用户目录>\Downloads\builder_-_建造者_-_铁锈百科(Rusted_Warfare_Wiki)_-_中文铁锈战争Wiki\DM_20261206135650_001.png"
)

SS = 4
SIZES = [16, 20, 24, 32, 48, 64, 96, 128, 256, 512]

# T 字结构：横 3 格 + 竖 2 格，格间 4px 透明缝
CS = 36
GAP = 4
STEP = CS + GAP
CANVAS = 3 * CS + 2 * GAP  # 116 x 116 —— T 字外接矩形即画布边界
TILES = [
    (0, 0), (STEP, 0), (2 * STEP, 0),   # 横 3
    (STEP, STEP), (STEP, 2 * STEP),     # 竖 2
]

BLUE = (47, 111, 181, 255)    # #2f6fb5
STROKE = (26, 26, 26, 255)    # #1a1a1a 格子描边（近黑，呼应 Tiled 原版黑边）
STROKE_W = 2                  # 逻辑像素

# 建造者：宽度 = 1.5 格；靠左贴边，完整显示不裁切
B_W = CS * 1.5
B_CX, B_CY = 46, 88
B_ANGLE = -45  # 顺时针 45°，顶部朝右上


def builder_image(k: int) -> Image.Image:
    """加载真图、按逻辑宽度放大到 k 倍分辨率并旋转，返回已 expand 的图。"""
    src = Image.open(BUILDER_SRC).convert("RGBA")
    bw = round(B_W * k)
    bh = round(src.height * bw / src.width)
    img = src.resize((bw, bh), Image.LANCZOS)
    return img.rotate(B_ANGLE, resample=Image.BICUBIC, expand=True)


def builder_placement(k: int) -> tuple[int, int, tuple[int, int, int, int]]:
    """返回 (旋转后 image 的左上角 x,y, alpha 内容 bbox)，左边缘与底边缘贴画布。"""
    img = builder_image(k)
    bb = img.getchannel("A").getbbox()
    # 内容左边缘贴 x=0，内容底边缘贴 y=CANVAS*k（完整显示，不裁切）
    x = -bb[0]
    y = CANVAS * k - bb[3]
    return x, y, bb


def make_svg() -> str:
    rects = "\n".join(
        f'    <rect x="{x + STROKE_W / 2}" y="{y + STROKE_W / 2}" '
        f'width="{CS - STROKE_W}" height="{CS - STROKE_W}" '
        f'fill="#2f6fb5" stroke="#1a1a1a" stroke-width="{STROKE_W}"/>'
        for x, y in TILES
    )
    bx, by, _ = builder_placement(1)
    bi = builder_image(1)
    b64 = base64.b64encode(BUILDER_SRC.read_bytes()).decode("ascii")
    rw, rh = bi.size
    # 画布上旋转后的 image 左上角 = (bx,by)，旋转中心 = image 自身中心
    rcx, rcy = bx + rw / 2, by + rh / 2
    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {CANVAS} {CANVAS}" width="{CANVAS}" height="{CANVAS}">
  <title>铁锈地图编辑器 logo</title>
  <desc>Tiled 风格纯色描边 T 字，建造者真图叠于左下部；透明底</desc>
  <g>
{rects}
  </g>
  <g transform="translate({bx} {by}) rotate({B_ANGLE} {rw / 2:.2f} {rh / 2:.2f})">
    <image x="0" y="0" width="{rw}" height="{rh}"
           href="data:image/png;base64,{b64}"/>
  </g>
</svg>
"""


def make(size: int) -> Image.Image:
    k = SS
    im = Image.new("RGBA", (CANVAS * k, CANVAS * k), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)

    # T 字：5 个纯色方块 + 内描边（描边画在格内，贴边格不会被裁）
    for x, y in TILES:
        box = (x * k, y * k, (x + CS) * k, (y + CS) * k)
        d.rectangle(box, fill=BLUE)
        d.rectangle(box, outline=STROKE, width=STROKE_W * k)

    # 建造者真图：超采样放大旋转后合成，左/底贴边且完整显示
    bx, by, _ = builder_placement(k)
    b = builder_image(k)
    im.alpha_composite(b, (bx, by))

    return im.resize((size, size), Image.LANCZOS)


(OUT / "logo.svg").write_text(make_svg(), encoding="utf-8")

imgs = {s: make(s) for s in SIZES}
for s in SIZES:
    imgs[s].save(OUT / f"logo-{s}.png")
imgs[512].save(OUT / "logo.png")

imgs[256].save(OUT / "logo.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("ok:", OUT, "canvas", CANVAS, "builder", builder_placement(SS)[:2])
