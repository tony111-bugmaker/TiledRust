// 双版本布局：一份控件表 + 两套百分比矩形，resize 只换矩形不重建
import { T } from './theme.js';

// 矩形单位：百分比 [左%, 上%, 宽%, 高%]，绘制/命中都读当前这套
// 竖屏 p：顶栏 + 右窄工具列 + 左下操作 + 底部抽屉
// 横屏 l：左菜单列 + 右工具列 + 底模式条 + 左下小地图
export const TOOL_IDS = ['select', 'brush', 'eraser', 'picker', 'fill', 'object'];
export const TOOL_LABEL = {
  select: '选择', brush: '画笔', eraser: '橡皮', picker: '吸管', fill: '填充', object: '对象',
};

function rect(x, y, w, h) { return [x, y, w, h]; }

export const CONTROLS = [
  { id: 'undo',   label: '撤销',   p: rect(2, 1, 13, 6),  l: rect(1, 2, 7, 11) },
  { id: 'redo',   label: '重做',   p: rect(16, 1, 13, 6), l: rect(1, 15, 7, 11) },
  { id: 'layer',  label: '图层',   p: rect(30, 1, 26, 6), l: rect(1, 28, 7, 11) },
  { id: 'visible',label: '显隐',   p: rect(57, 1, 15, 6), l: rect(1, 41, 7, 11) },
  { id: 'save',   label: '保存',   p: rect(73, 1, 25, 6), l: rect(1, 54, 7, 11) },
  { id: 'open',   label: '打开',   p: rect(73, 8, 25, 6), l: rect(1, 67, 7, 11) },
  { id: 'graph',  label: '节点图', p: rect(2, 8, 26, 6),  l: rect(1, 80, 7, 11) },
  { id: 'fit',    label: '适应',   p: rect(29, 8, 18, 6), l: rect(1, 93, 7, 6) },
  // 工具列：竖屏右侧窄列（纵向），横屏右侧列（纵向，靠上）
  ...TOOL_IDS.map((id, i) => ({
    id: `tool:${id}`, label: TOOL_LABEL[id], tool: id,
    p: rect(81, 15 + i * 11, 17, 10),
    l: rect(93, 2 + i * 12, 6, 11),
  })),
  // 竖屏左下操作 / 横屏底部模式条
  { id: 'tileset', label: '图块', p: rect(2, 90, 30, 8), l: rect(10, 91, 20, 8) },
  { id: 'props',   label: '属性', p: rect(33, 90, 20, 8), l: rect(31, 91, 20, 8) },
  { id: 'mode',    label: '模式', p: rect(54, 90, 20, 8), l: rect(52, 91, 20, 8) },
  { id: 'menu',    label: '菜单', p: rect(75, 90, 23, 8), l: rect(73, 91, 26, 8) },
];

export class Layout {
  constructor() {
    this.landscape = false;
    this.w = 0; this.h = 0; this.dpr = 1;
    this.insets = { top: 0, right: 0, bottom: 0, left: 0 };
    this.rects = new Map();
  }

  // 读取 CSS 安全区（由 index.html 的 viewport-fit=cover 提供）
  readInsets() {
    const probe = document.createElement('div');
    probe.style.cssText = 'position:fixed;top:0;left:0;right:0;bottom:0;pointer-events:none;visibility:hidden;'
      + 'padding:env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left)';
    document.body.appendChild(probe);
    const cs = getComputedStyle(probe);
    const num = v => parseFloat(v || '0') || 0;
    this.insets = {
      top: num(cs.paddingTop), right: num(cs.paddingRight),
      bottom: num(cs.paddingBottom), left: num(cs.paddingLeft),
    };
    probe.remove();
  }

  // 只在尺寸/方向变化时调用；不重建任何控件
  resize(w, h, dpr = 1) {
    this.w = w; this.h = h; this.dpr = dpr;
    this.landscape = w > h;
    this.readInsets();
    const x0 = this.insets.left, y0 = this.insets.top;
    const aw = Math.max(1, w - this.insets.left - this.insets.right);
    const ah = Math.max(1, h - this.insets.top - this.insets.bottom);
    this.rects.clear();
    for (const c of CONTROLS) {
      const a = this.landscape ? c.l : c.p;
      this.rects.set(c.id, {
        x: x0 + aw * a[0] / 100,
        y: y0 + ah * a[1] / 100,
        w: aw * a[2] / 100,
        h: ah * a[3] / 100,
      });
    }
  }

  rect(id) { return this.rects.get(id) || null; }
  control(id) { return CONTROLS.find(c => c.id === id) || null; }
  all() { return CONTROLS; }
  // 画布可用区（扣掉面板占位，竖屏底抽屉展开时由外部覆盖）
  canvasRect() {
    const i = this.insets;
    return { x: i.left, y: i.top, w: Math.max(1, this.w - i.left - i.right), h: Math.max(1, this.h - i.top - i.bottom) };
  }
}
