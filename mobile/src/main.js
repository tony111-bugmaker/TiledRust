// 手机版主装配：核心 + 双布局 + 渲染 + 手势 + 文件 + 节点图入口
import {
  parseTmx, serializeTmx, createBlankDocument, MapDocument, TileLayer, ObjectLayer, MapObject,
  PropertyBag, Camera, makeGid, splitGid, UndoStack, DrawCommand, BatchCommand, ObjectCommand, snapshot,
  ensureUniqueTriggerId, splitRefs, rewriteRefsOnRename,
} from './core/index.js';
import { Layout, TOOL_LABEL } from './ui/layout.js';
import { Renderer } from './ui/renderer.js';
import { Gestures } from './ui/gestures.js';
import { hitControl, hitObject, objectsInRect, cellsInRect } from './ui/hit.js';
import { T } from './ui/theme.js';
import { GraphView } from './graph/index.js';
import { learnRules, computeAutomap, findLayer, normalizeMarker } from './core/automap.js';
import { readFileText, writeFileText, pickFile, pickTileImages, friendlyMessage } from './platform/bridge.js';

const canvas = document.getElementById('app');
const toastEl = document.getElementById('toast');
const probeEl = document.getElementById('probe');
const modalEl = document.getElementById('modal');
const modalBox = document.getElementById('modalBox');

const state = {
  doc: null,
  saveUri: '',             // 最近一次 SAF 文档 URI，用于直接写回
  tileImages: {},          // basename -> dataURL，导入的图集 PNG
  automap: false,          // 绘制时自动地图
  automapModel: null,      // 从地图学到的 set→Ground/Items 规则
  camera: new Camera(1, 0, 0, 20, 20),
  undo: new UndoStack(),
  tool: 'select',
  brushGid: 1,
  selected: null,           // { object, layer } 或 { cells, layer }
  activeLayer: null,
  hoverCell: null,
  marquee: null,
  status: '',
  activeControl: null,
  getTileImage: null,
  debug: false,
};
const layout = new Layout();
const renderer = new Renderer(canvas, layout, state);

function toast(msg, ms = 2200) {
  toastEl.textContent = msg;
  toastEl.classList.add('show');
  clearTimeout(toast._t);
  toast._t = setTimeout(() => toastEl.classList.remove('show'), ms);
}

// ---------- 弹窗（替代 prompt/confirm/alert） ----------
function closeModal() { modalEl.classList.remove('show'); modalBox.innerHTML = ''; }
function showModal(title, bodyHtml, buttons) {
  modalBox.innerHTML = `<h3>${title}</h3>${bodyHtml}<div class="row"></div>`;
  const row = modalBox.querySelector('.row');
  for (const [label, fn] of buttons) {
    const b = document.createElement('button');
    b.textContent = label;
    b.onclick = () => { const v = fn(modalBox); if (v !== false) closeModal(); };
    row.appendChild(b);
  }
  modalEl.classList.add('show');
  return modalBox;
}
function alertBox(title, text) { showModal(title, `<div>${text}</div>`, [['知道了', () => {}]]); }
function confirmBox(title, text, onYes) {
  showModal(title, `<div>${text}</div>`, [['取消', () => {}], ['确定', () => { onYes(); }]]);
}

// ---------- 视口 ----------
function doResize() {
  const w = window.innerWidth, h = window.innerHeight, dpr = Math.min(window.devicePixelRatio || 1, 3);
  layout.resize(w, h, dpr);
  renderer.resize(w, h, dpr);
  graph.resize();
  renderer.markDirty();
  updateProbe();
}
window.addEventListener('resize', doResize);
window.addEventListener('orientationchange', () => setTimeout(doResize, 100));

// ---------- 地图载入 / 保存 ----------
function setDoc(doc, path = '') {
  state.doc = doc;
  doc.dirty = true; // 刚打开/新建尚未由本应用写盘
  state.saveUri = '';
  state.automap = false; state.automapModel = null;
  state.camera = doc.makeCamera();
  state.camera.scale = 1;
  state.activeLayer = doc.tileLayers()[0] || doc.layers[0] || null;
  state.undo.clear();
  state.selected = null;
  state.marquee = null;
  renderer.clearTileCache();
  renderer.markDirty();
  if (path) state.status = path.split(/[\\/]/).pop();
  fitView();
}

function fitView() {
  if (!state.doc) return;
  state.camera.fit(state.doc.worldRect(), layout.w, layout.h, 28);
  renderer.markDirty();
}

async function openMap() {
  try {
    const r = await pickFile(['.tmx', '.xml']);
    if (!r) return; // 取消：静默
    const text = await readFileText(r);
    const doc = parseTmx(text, { path: r.name || '' });
    setDoc(doc, r.name || '');
    // 拿到持久写权限时，后续「保存」直接写回原文件
    if (r.writable && r.uri) state.saveUri = r.uri;
    toast(`已打开 ${doc.width}×${doc.height} 地图`);
  } catch (e) { alertBox('打开失败', friendlyMessage(e, '文件读取失败')); }
}

async function saveMap(forceSaveAs = false) {
  if (!state.doc) return toast('还没有地图');
  try {
    const text = serializeTmx(state.doc);
    const name = (state.doc.path || '地图').split(/[\\/]/).pop().replace(/\.tmx$/i, '') + '.tmx';
    const res = await writeFileText(text, {
      name,
      uri: forceSaveAs ? '' : state.saveUri,
    });
    if (!res) return; // 取消：静默
    state.saveUri = res.uri || '';
    state.doc.path = res.name || name;
    state.doc.dirty = false;
    renderer.markDirty();
    toast((res.mode === 'overwrite' ? '已写回 ' : '已另存为 ') + (res.name || name));
  } catch (e) {
    // 持久 URI 权限失效：清空后自动重弹另存为
    if (e?.code === 'URI_PERMISSION_EXPIRED' && !forceSaveAs) {
      state.saveUri = '';
      return saveMap(true);
    }
    alertBox('保存失败', friendlyMessage(e, '文件写入失败'));
  }
}

function newMap() {
  showModal('新建空白地图', `
    <div>宽度 <input id="nmw" type="number" value="40" min="1" max="500"></div>
    <div>高度 <input id="nmh" type="number" value="30" min="1" max="500"></div>
    <div>格宽 <input id="ntw" type="number" value="20" min="4" max="128"></div>
    <div>格高 <input id="nth" type="number" value="20" min="4" max="128"></div>`, [
    ['取消', () => {}],
    ['创建', box => {
      const w = Math.max(1, Math.min(500, +box.querySelector('#nmw').value || 40));
      const h = Math.max(1, Math.min(500, +box.querySelector('#nmh').value || 30));
      const tw = Math.max(4, +box.querySelector('#ntw').value || 20);
      const th = Math.max(4, +box.querySelector('#nth').value || 20);
      const doc = createBlankDocument(w, h, tw, th);
      setDoc(doc, '新地图.tmx');
      toast(`已创建 ${w}×${h} 空白地图`);
    }],
  ]);
}

// ---------- 编辑操作 ----------
function activeTileLayer() {
  if (!state.doc) return null;
  const l = state.activeLayer;
  return l instanceof TileLayer ? l : state.doc.tileLayers()[0] || null;
}
function activeObjectLayer() {
  if (!state.doc) return null;
  const l = state.activeLayer;
  return l instanceof ObjectLayer ? l : null;
}

function toggleAutomap() {
  if (!state.doc) return toast('先打开一张地图');
  if (state.automap) {
    state.automap = false;
    return toast('绘制时自动地图：关');
  }
  const setLayer = findLayer(state.doc, 'set');
  if (!setLayer || setLayer.kind !== 'tile') return toast('地图没有 set 层，无法自动地图');
  state.automapModel = learnRules(state.doc);
  state.automap = true;
  state.activeLayer = setLayer;
  renderer.markDirty();
  toast(state.automapModel.rules.size
    ? `绘制时自动地图：开（学到 ${state.automapModel.rules.size} 条过渡规则，写 set 层）`
    : '绘制时自动地图：开（只写 set 层，未找到可学习的过渡）');
}

function updateHover(p) {
  if (!state.doc) return;
  if (state.tool === 'brush' || state.tool === 'eraser' || state.tool === 'fill') {
    state.hoverCell = state.camera.screenToCell(p.x, p.y);
    renderer.markDirty();
  }
}

let drawing = null;

// 自动地图：落笔目标层 + 过渡结果合并进同一撤销批次
function automapTarget(layer) {
  return (state.automap && state.automapModel?.set) ? state.automapModel.set : layer;
}
function pushAuto(bucket, name, idx, old, nv) {
  let m = bucket.get(name);
  if (!m) { m = new Map(); bucket.set(name, m); }
  const prev = m.get(idx);
  if (prev) prev[2] = nv >>> 0;
  else m.set(idx, [idx, old >>> 0, nv >>> 0]);
}
function runAutomap(cells, bucket) {
  if (!state.automap || !state.automapModel) return;
  const changes = computeAutomap(state.doc, state.automapModel, cells);
  for (const [name, diffs] of changes) {
    const layer = findLayer(state.doc, name);
    if (!layer) continue;
    for (const [idx, old, nv] of diffs) {
      pushAuto(bucket, name, idx, old, nv);
      layer.cells[idx] = nv >>> 0;
      layer.dirty = true;
    }
  }
  if (changes.size) { state.doc.dirty = true; renderer.markDirty(); }
}
function pushAutoCommands(batch, bucket) {
  for (const [name, m] of bucket) {
    if (!m.size) continue;
    const layer = findLayer(state.doc, name);
    if (!layer) continue;
    batch.add(new DrawCommand(state.doc, layer, [...m.values()], {
      skipFirstRedo: true, text: '自动映射 ' + name,
      refresh: () => renderer.markDirty(),
    }));
  }
}

function drawStart(p) {
  if (!state.doc) return;
  if (state.tool === 'picker') { pickTile(p); state.tool = 'brush'; renderer.markDirty(); return; }
  if (state.tool === 'select') return;
  const cell = state.camera.screenToCell(p.x, p.y);
  state.hoverCell = cell;
  if (state.tool === 'object') { placeObject(p); return; }
  if (state.tool === 'fill') { floodFill(cell); return; }
  const layer = automapTarget(activeTileLayer());
  if (!layer || !layer.inBounds(cell.col, cell.row)) return;
  drawing = { layer, changes: [], auto: new Map(), mergeId: Date.now() % 100000 };
  applyBrush(cell);
}
function drawMove(p) {
  if (!drawing) return;
  const cell = state.camera.screenToCell(p.x, p.y);
  applyBrush(cell);
  state.hoverCell = cell;
  renderer.markDirty();
}
function drawEnd() {
  if (!drawing) return;
  const batch = new BatchCommand(state.automap ? '绘制并自动地图' : '绘制图块');
  if (drawing.changes.length) {
    batch.add(new DrawCommand(state.doc, drawing.layer, drawing.changes, {
      skipFirstRedo: true, mergeId: drawing.mergeId,
      refresh: () => renderer.markDirty(),
    }));
  }
  pushAutoCommands(batch, drawing.auto);
  if (batch.children.length) state.undo.push(batch);
  drawing = null;
  renderer.markDirty();
}
function applyBrush(cell) {
  const layer = drawing.layer;
  if (!layer.inBounds(cell.col, cell.row)) return;
  const idx = layer.index(cell.col, cell.row);
  if (drawing.changes.some(c => c[0] === idx)) return;
  const old = layer.get(cell.col, cell.row);
  const nv = state.tool === 'eraser' ? 0
    : state.automap ? normalizeMarker(state.doc, state.brushGid)
    : makeGid(splitGid(state.brushGid).gid);
  layer.cells[idx] = nv;
  layer.dirty = true; state.doc.dirty = true;
  drawing.changes.push([idx, old, nv]);
  runAutomap([cell], drawing.auto);
  renderer.markDirty();
}
function pickTile(p) {
  const cell = state.camera.screenToCell(p.x, p.y);
  const l = automapTarget(activeTileLayer());
  if (!l || !l.inBounds(cell.col, cell.row)) return;
  const raw = l.get(cell.col, cell.row);
  if (raw) { state.brushGid = raw; toast(`已取色 GID ${splitGid(raw).gid}`); renderer.markDirty(); }
}
function floodFill(start) {
  const layer = automapTarget(activeTileLayer());
  if (!layer || !layer.inBounds(start.col, start.row)) return;
  const old = layer.get(start.col, start.row);
  const nv = state.automap ? normalizeMarker(state.doc, state.brushGid) : makeGid(splitGid(state.brushGid).gid);
  if (old === nv) return;
  const n = layer.width * layer.height;
  const seen = new Uint8Array(n);
  const stack = [layer.index(start.col, start.row)];
  const changes = [], filled = [];
  while (stack.length) {
    const idx = stack.pop();
    if (seen[idx]) continue; seen[idx] = 1;
    if (layer.cells[idx] !== old) continue;
    layer.cells[idx] = nv; changes.push([idx, old, nv]);
    filled.push({ col: idx % layer.width, row: Math.floor(idx / layer.width) });
    const c = idx % layer.width, r = Math.floor(idx / layer.width);
    if (c > 0) stack.push(idx - 1);
    if (c < layer.width - 1) stack.push(idx + 1);
    if (r > 0) stack.push(idx - layer.width);
    if (r < layer.height - 1) stack.push(idx + layer.width);
  }
  layer.dirty = true; state.doc.dirty = true;
  const auto = new Map();
  runAutomap(filled, auto);
  const batch = new BatchCommand(state.automap ? '填充并自动地图' : '填充图块');
  if (changes.length) batch.add(new DrawCommand(state.doc, layer, changes, { skipFirstRedo: true, refresh: () => renderer.markDirty() }));
  pushAutoCommands(batch, auto);
  if (batch.children.length) state.undo.push(batch);
  toast(`填充了 ${changes.length} 格`);
  renderer.markDirty();
}
function placeObject(p) {
  const layer = activeObjectLayer() || state.doc.objectLayers()[0];
  if (!layer) return toast('当前地图没有对象层，请在桌面端添加');
  const wpt = state.camera.toWorld(p.x, p.y);
  const before = snapshot(layer);
  const obj = new MapObject({
    objectId: state.doc.allocateObjectId(),
    name: '新对象', type: 'basic',
    x: Math.round(wpt.x), y: Math.round(wpt.y),
    width: state.doc.tileW, height: state.doc.tileH,
    properties: new PropertyBag(),
  });
  ensureUniqueTriggerId(state.doc, obj);
  layer.objects.push(obj); layer.dirty = true; state.doc.dirty = true;
  state.undo.push(new ObjectCommand(layer, before, snapshot(layer), '添加对象', () => renderer.markDirty()));
  state.selected = { object: obj, layer };
  toast('已添加对象');
  renderer.markDirty();
}

function tapSelect(p) {
  const layer = activeObjectLayer();
  const w = state.camera.toWorld(p.x, p.y);
  if (layer) {
    const o = hitObject(layer.objects, w.x, w.y, state.doc.tileW, state.doc.tileH);
    if (o) { state.selected = { object: o, layer }; renderer.markDirty(); return; }
  }
  state.selected = null; renderer.markDirty();
}
function marqueeStart() { state.marquee = null; }
function marqueeMove(p1, p2) {
  const a = state.camera.toWorld(p1.x, p1.y), b = state.camera.toWorld(p2.x, p2.y);
  const rect = { x: Math.min(a.x, b.x), y: Math.min(a.y, b.y), w: Math.abs(a.x-b.x), h: Math.abs(a.y-b.y) };
  const layer = activeObjectLayer();
  rect.count = layer ? objectsInRect(layer.objects, rect, state.doc.tileW, state.doc.tileH).length : 0;
  state.marquee = rect;
  renderer.markDirty();
}
function marqueeEnd() {
  const m = state.marquee;
  state.marquee = null;
  if (!m || m.w < 8 || m.h < 8) { renderer.markDirty(); return; }
  const layer = activeObjectLayer();
  if (layer) {
    const hits = objectsInRect(layer.objects, m, state.doc.tileW, state.doc.tileH);
    state.selected = hits.length ? { objects: hits, layer } : null;
    toast(`框选了 ${hits.length} 个对象`);
  }
  renderer.markDirty();
}
function marqueeCancel() { state.marquee = null; renderer.markDirty(); }

function zoomPan(base, pts) {
  const cam = state.camera;
  const cx = pts.reduce((s, p) => s + p.x, 0) / pts.length;
  const cy = pts.reduce((s, p) => s + p.y, 0) / pts.length;
  const dist = pts.length >= 2 ? Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) : base.dist;
  if (base.dist > 1) cam.scale = cam.clampScale(base.scale * (dist / base.dist));
  cam.offsetX = base.offX + (cx - base.cx);
  cam.offsetY = base.offY + (cy - base.cy);
  renderer.markDirty();
}

function longPress(p) {
  if (state.tool !== 'select') { pickTile(p); return; }
  tapSelect(p);
  if (!state.selected?.object) return;
  const o = state.selected.object;
  showModal('对象操作', `<div>对象：${o.name || o.type || o.objectId}</div>
    <div>名称 <input id="oname" value="${escapeHtml(o.name)}"></div>
    <div>类型 <input id="otype" value="${escapeHtml(o.type)}"></div>`, [
    ['取消', () => {}],
    ['删除', () => deleteSelected()],
    ['应用', box => {
      const layer = state.selected.layer, before = snapshot(layer);
      o.name = box.querySelector('#oname').value;
      o.type = box.querySelector('#otype').value;
      layer.dirty = true; state.doc.dirty = true;
      state.undo.push(new ObjectCommand(layer, before, snapshot(layer), '编辑对象', () => renderer.markDirty()));
      renderer.markDirty();
    }],
  ]);
}
function deleteSelected() {
  if (!state.selected?.object || !state.selected.layer) return;
  const layer = state.selected.layer, before = snapshot(layer);
  const obj = state.selected.object;
  layer.objects = layer.objects.filter(o => o !== obj);
  layer.dirty = true; state.doc.dirty = true;
  state.undo.push(new ObjectCommand(layer, before, snapshot(layer), '删除对象', () => renderer.markDirty()));
  state.selected = null; renderer.markDirty(); toast('已删除对象');
}
function escapeHtml(s) { return String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }

// ---------- 控件点击 ----------
function tapControl(c) {
  state.activeControl = c.id;
  setTimeout(() => { state.activeControl = null; renderer.markDirty(); }, 160);
  const id = c.id;
  if (id.startsWith('tool:')) {
    state.tool = c.tool;
    toast('工具：' + TOOL_LABEL[c.tool]);
    renderer.markDirty();
    return;
  }
  switch (id) {
    case 'undo': if (state.undo.undo()) { renderer.markDirty(); toast('已撤销'); } break;
    case 'redo': if (state.undo.redo()) { renderer.markDirty(); toast('已重做'); } break;
    case 'fit': fitView(); break;
    case 'save': saveMap(); break;
    case 'open': openMap(); break;
    case 'graph': graph.open(state); break;
    case 'visible': cycleLayer(); break;
    case 'layer': chooseLayer(); break;
    case 'tileset': chooseTileset(); break;
    case 'props': showProps(); break;
    case 'menu': showMenu(); break;
    case 'mode': toast('当前模式：' + (layout.landscape ? '精细编辑（横屏）' : '基础编辑（竖屏）')); break;
  }
  renderer.markDirty();
}

function cycleLayer() {
  if (!state.doc?.layers.length) return;
  const i = state.doc.layers.indexOf(state.activeLayer);
  state.activeLayer = state.doc.layers[(i + 1) % state.doc.layers.length];
  toast('图层：' + state.activeLayer.name);
  renderer.markDirty();
}
function chooseLayer() {
  if (!state.doc?.layers.length) return toast('没有图层');
  const html = state.doc.layers.map((l, i) => `<div>${i+1}. ${escapeHtml(l.name)} (${l.kind}) ${l.visible?'':'[隐藏]'}</div>`).join('');
  showModal('选择图层', html, [...state.doc.layers.slice(0, 6).map((l, i) => [String(i+1), () => { state.activeLayer = l; renderer.markDirty(); }]), ['取消', () => {}]]);
}
function chooseTileset() {
  if (!state.doc?.tilesets.length) return toast('没有图块集');
  renderTilesetModal(state.doc.tilesets[0]);
}
function renderTilesetModal(ts) {
  const total = Math.min(ts.count || 1, 96);
  let html = `<div>图块集 <b>${escapeHtml(ts.name)}</b> · ${ts.count} 格${ts.imageSource ? ' · ' + escapeHtml(ts.imageSource) : ''}</div>`;
  if (state.doc.tilesets.length > 1) {
    html += `<div class="row" style="margin-top:6px;flex-wrap:wrap;">` + state.doc.tilesets.map((x, i) =>
      `<button data-ts="${i}" style="flex:0 0 auto;padding:4px 9px;${x === ts ? 'background:#2f7fd6;' : ''}">${i + 1}</button>`).join('') + `</div>`;
  }
  html += `<div class="tilegrid" id="tilegrid">` + Array.from({ length: total }, (_, id) =>
    `<canvas data-tid="${id}" width="40" height="40" title="本地 ID ${id}"></canvas>`).join('') + `</div>`;
  if (total < (ts.count || 0)) html += `<div>仅显示前 ${total} 格</div>`;
  const box = showModal('选择图块', html, [
    ['导入图集图片', () => { importTileImages(); return false; }],
    ['取消', () => {}],
  ]);
  box.querySelectorAll('canvas[data-tid]').forEach(cv => {
    cv.onclick = () => {
      const id = +cv.dataset.tid;
      state.brushGid = makeGid(ts.firstGid + id);
      toast('画笔 GID ' + (ts.firstGid + id));
      renderer.markDirty(); closeModal();
    };
  });
  box.querySelectorAll('button[data-ts]').forEach(b => {
    b.onclick = () => renderTilesetModal(state.doc.tilesets[+b.dataset.ts]);
  });
  drawTileThumbs(box, ts);
}
function drawTileThumbs(box, ts) {
  box.querySelectorAll('canvas[data-tid]').forEach(cv => {
    const id = +cv.dataset.tid, cx = cv.getContext('2d');
    cx.imageSmoothingEnabled = false;
    cx.clearRect(0, 0, cv.width, cv.height);
    const img = renderer.tileImageRaw(ts, id);
    if (img) cx.drawImage(img, 0, 0, cv.width, cv.height);
    else { cx.fillStyle = '#39434d'; cx.fillRect(0, 0, cv.width, cv.height); }
    if (makeGid(ts.firstGid + id) === state.brushGid) {
      cx.strokeStyle = '#7fd0ff'; cx.lineWidth = 3; cx.strokeRect(1, 1, cv.width - 2, cv.height - 2);
    }
  });
}
async function importTileImages() {
  try {
    const r = await pickTileImages();
    if (!r || !r.files?.length) return toast('已取消导入');
    const map = { ...state.tileImages };
    for (const f of r.files) map[(f.name || '').split(/[\\/]/).pop().toLowerCase()] = f.data;
    renderer.setTileImages(map);
    toast(`已导入 ${r.files.length} 张图集图片`);
    // 图片解码是异步的，稍后重绘一次缩略图
    setTimeout(() => {
      if (modalEl.classList.contains('show') && modalBox.querySelector('#tilegrid')) {
        drawTileThumbs(modalBox, state.doc.tilesets[0]);
      }
    }, 600);
  } catch (e) { toast('导入失败：' + friendlyMessage(e)); }
}
function showProps() {
  const o = state.selected?.object;
  if (!o) return toast('先选中一个对象');
  showModal('对象属性', `<div>名称 <input id="pname" value="${escapeHtml(o.name)}"></div>
    <div>触发器 ID <input id="pid" value="${escapeHtml(o.properties.get('id')||'')}"></div>
    <div>主要属性：${Object.entries(o.properties.values).slice(0,8).map(([k,v])=>`<div>${escapeHtml(k)} = ${escapeHtml(v)}</div>`).join('') || '（无）'}</div>`, [
    ['取消', () => {}],
    ['应用', b => {
      const layer = state.selected.layer, before = snapshot(layer);
      o.name = b.querySelector('#pname').value;
      const id = b.querySelector('#pid').value;
      const oldId = o.properties.get('id');
      if (oldId && id && oldId !== id) rewriteRefsOnRename(state.doc, oldId, id);
      if (id) o.properties.set('id', id);
      layer.dirty = true; state.doc.dirty = true;
      state.undo.push(new ObjectCommand(layer, before, snapshot(layer), '编辑属性', () => renderer.markDirty()));
      renderer.markDirty();
    }],
  ]);
}
function showMenu() {
  showModal('菜单', `<div>1. 新建空白地图　2. 打开 TMX　3. 保存 TMX</div>
    <div>4. 适应窗口　5. 触发器节点图　6. 调试探针 ${state.debug?'[开]':'[关]'}</div>
    <div>提示：选择工具下双指框选、三指缩放；其他工具双指缩放</div>`, [
    ['新建', () => newMap()], ['打开', () => openMap()], ['保存', () => saveMap()],
    ['另存为', () => saveMap(true)],
    ['图集图片', () => importTileImages()],
    ['自动地图', () => toggleAutomap()],
    ['适应', () => fitView()], ['节点图', () => graph.open(state)],
    ['探针', () => { state.debug = !state.debug; probeEl.style.display = state.debug ? 'block' : 'none'; renderer.markDirty(); }],
    ['关闭', () => {}],
  ]);
}

function updateProbe() {
  if (!state.debug) return;
  const c = state.camera;
  probeEl.textContent = `手指 ${gestures.pointers.size} · 手势 ${gestures.mode || '-'}\n`
    + `缩放 ${c.scale.toFixed(2)} · 偏移 ${c.offsetX.toFixed(0)},${c.offsetY.toFixed(0)}\n`
    + `工具 ${state.tool} · ${layout.landscape ? '横屏' : '竖屏'} ${layout.w}×${layout.h}`;
}

// ---------- 初始化 ----------
const gestures = new Gestures(canvas, layout, state, {
  drawStart, drawMove, drawEnd, hover: updateHover,
  tap: tapSelect, longPress,
  marqueeStart, marqueeMove, marqueeEnd, marqueeCancel,
  zoomPan, fit: fitView,
  pan: (dx, dy) => { state.camera.pan(dx, dy); renderer.markDirty(); },
  tapControl,
  probe: updateProbe,
});

const graph = new GraphView(document.getElementById('graph'), state, {
  onDirty: () => renderer.markDirty(),
  toast,
});

doResize();
renderer.start();

// PC 浏览器可直接把 TMX 拖进窗口
window.addEventListener('dragover', e => e.preventDefault());
window.addEventListener('drop', async e => {
  e.preventDefault();
  const f = e.dataTransfer?.files?.[0];
  if (!f) return;
  const text = await f.text();
  try { setDoc(parseTmx(text, { path: f.name }), f.name); toast('已拖入 ' + f.name); }
  catch (err) { alertBox('打开失败', String(err.message || err)); }
});

// 自测入口：连点画布标题区 5 次
let tapCount = 0, tapTimer = null;
canvas.addEventListener('click', () => {
  tapCount++;
  clearTimeout(tapTimer);
  tapTimer = setTimeout(() => { tapCount = 0; }, 1200);
  if (tapCount >= 5) { tapCount = 0; location.href = './tools/selftest.html'; }
});

window.__rwmap = { state, layout, renderer, graph, parseTmx, serializeTmx };
