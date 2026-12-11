// 交互验证：加载金样 TMX → 绘制 → 撤销 → 节点图 → 写回
import puppeteer from 'puppeteer-core';
import fs from 'node:fs';

const EDGE = 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';
const browser = await puppeteer.launch({ executablePath: EDGE, headless: 'new', args: ['--no-sandbox', '--disable-gpu'] });
const page = await browser.newPage();
await page.setViewport({ width: 1600, height: 720, deviceScaleFactor: 1, isMobile: true, hasTouch: true });
const errors = [];
page.on('pageerror', e => errors.push(e.message));
await page.goto('http://127.0.0.1:5173/', { waitUntil: 'networkidle0' });

// 直接注入金样地图（绕过文件选择器）
const tmxText = fs.readFileSync('tests/golden_simple.tmx', 'utf8');
const loaded = await page.evaluate(async (text) => {
  const w = window.__rwmap;
  const doc = w.parseTmx(text, { path: 'golden_simple.tmx' });
  w.state.doc = doc;
  w.state.camera = doc.makeCamera();
  w.state.camera.fit(doc.worldRect(), w.layout.w, w.layout.h, 28);
  w.state.activeLayer = doc.tileLayers()[0];
  w.renderer.markDirty();
  return { w: doc.width, h: doc.height, layers: doc.layers.length, objects: doc.allObjects().length };
}, tmxText);
console.log('加载地图:', JSON.stringify(loaded));
await new Promise(r => setTimeout(r, 500));
await page.screenshot({ path: 'tools/shot_map.png' });

// 模拟点击「画笔」工具（横屏右列第2个 = tool:brush）
const brushRect = await page.evaluate(() => {
  const w = window.__rwmap; return w.layout.rect('tool:brush');
});
await page.mouse.click(brushRect.x + brushRect.w/2, brushRect.y + brushRect.h/2);
const tool = await page.evaluate(() => window.__rwmap.state.tool);
console.log('切工具:', tool);

// 在画布中间拖动画笔（单指 = 鼠标）
await page.mouse.move(700, 300);
await page.mouse.down();
await page.mouse.move(760, 340, { steps: 5 });
await page.mouse.up();
const afterDraw = await page.evaluate(() => {
  const w = window.__rwmap;
  const l = w.state.doc.tileLayers()[0];
  const nz = Array.from(l.cells).filter(c => c !== 0).length;
  return { undo: w.state.undo.index, dirty: w.state.doc.dirty, nonzero: nz };
});
console.log('绘制后:', JSON.stringify(afterDraw));

// 撤销
const undoRect = await page.evaluate(() => window.__rwmap.layout.rect('undo'));
await page.mouse.click(undoRect.x + undoRect.w/2, undoRect.y + undoRect.h/2);
const afterUndo = await page.evaluate(() => ({ undo: window.__rwmap.state.undo.index }));
console.log('撤销后:', JSON.stringify(afterUndo));

// 打开节点图
const graphRect = await page.evaluate(() => window.__rwmap.layout.rect('graph'));
await page.mouse.click(graphRect.x + graphRect.w/2, graphRect.y + graphRect.h/2);
await new Promise(r => setTimeout(r, 500));
const graphInfo = await page.evaluate(() => ({
  opened: window.__rwmap.graph.opened,
  nodes: Object.keys(window.__rwmap.graph.g.nodes).length,
  edges: window.__rwmap.graph.g.edges.length,
  visible: getComputedStyle(document.getElementById('graph')).display,
}));
console.log('节点图:', JSON.stringify(graphInfo));
await page.screenshot({ path: 'tools/shot_graph.png' });

// 节点图加节点
await page.evaluate(() => document.querySelector('[data-a="add"]').click());
await new Promise(r => setTimeout(r, 300));
const afterAdd = await page.evaluate(() => ({
  nodes: Object.keys(window.__rwmap.graph.g.nodes).length,
  inspector: getComputedStyle(document.getElementById('ginspector')).display,
}));
console.log('加节点后:', JSON.stringify(afterAdd));

// 写回地图
await page.evaluate(() => document.querySelector('[data-a="save"]').click());
await new Promise(r => setTimeout(r, 300));
const afterSave = await page.evaluate(() => ({
  objects: window.__rwmap.state.doc.allObjects().length,
  undo: window.__rwmap.state.undo.index,
}));
console.log('写回后:', JSON.stringify(afterSave));

console.log('错误:', errors.length ? errors.join(' | ') : '无');
await browser.close();
