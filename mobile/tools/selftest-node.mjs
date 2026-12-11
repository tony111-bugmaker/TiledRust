// Node 端核心层自测：注入 DOMParser/XMLSerializer 后 import 同一份 core
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { DOMParser, XMLSerializer } from '@xmldom/xmldom';

globalThis.DOMParser = DOMParser;
globalThis.XMLSerializer = XMLSerializer;
globalThis.atob = s => Buffer.from(s, 'base64').toString('binary');
globalThis.btoa = s => Buffer.from(s, 'binary').toString('base64');

const core = await import('../src/core/index.js');
const {
  splitGid, makeGid, Camera, PropertyBag, TileLayer, ObjectLayer, MapObject,
  UndoStack, DrawCommand, decodeData, encodeData, parseTmx, serializeTmx,
  splitRefs, rewriteRefsOnRename, ensureUniqueTriggerId,
} = core;

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
let pass = 0, fail = 0;
const results = [];
function check(name, fn) {
  try { fn(); pass++; results.push(['PASS', name]); }
  catch (e) { fail++; results.push(['FAIL', name, e.message]); }
}
function assert(cond, msg = '断言失败') { if (!cond) throw new Error(msg); }
function eq(a, b, msg = '') { if (a !== b) throw new Error(`${msg} 期望 ${b} 实际 ${a}`); }

check('GID 四翻转位往返', () => {
  for (const [h, v, d] of [[0,0,0],[1,0,0],[0,1,0],[0,0,1],[1,1,1]]) {
    const raw = makeGid(12345, !!h, !!v, !!d);
    const s = splitGid(raw);
    eq(s.gid, 12345, 'gid'); eq(s.h, !!h, 'h'); eq(s.v, !!v, 'v'); eq(s.d, !!d, 'd');
  }
});

check('Camera 往返与 fit', () => {
  const c = new Camera(0.75, 120, -30);
  const s = c.toScreen(100, 200);
  const w = c.toWorld(s.x, s.y);
  assert(Math.abs(w.x - 100) < 1e-6 && Math.abs(w.y - 200) < 1e-6);
  c.fit({ x:0, y:0, w:800, h:600 }, 400, 300, 0);
  eq(c.scale, 0.5);
});

check('PropertyBag 类型保持', () => {
  const b = new PropertyBag();
  b.set('a', '1', 'int'); b.set('b', '中文');
  eq(b.get('a'), '1'); eq(b.types.a, 'int'); eq(b.get('missing', 'x'), 'x');
  eq(b.clone().get('b'), '中文');
});

check('TileLayer index/get/set', () => {
  const l = new TileLayer({ width: 10, height: 10 });
  eq(l.index(3, 4), 43);
  l.set(3, 4, 7); eq(l.get(3, 4), 7);
  assert(l.dirty); assert(!l.inBounds(-1, 0));
});

check('UndoStack push/undo/redo + 合并', () => {
  const doc = { dirty: false }, layer = { cells: new Uint32Array(10), dirty: false };
  const st = new UndoStack();
  st.push(new DrawCommand(doc, layer, [[0,0,1]], { mergeId: 5 }));
  eq(layer.cells[0], 1); assert(st.canUndo && !st.canRedo);
  st.push(new DrawCommand(doc, layer, [[1,0,2]], { mergeId: 5 }));
  eq(st.index, 1, '同 mergeId 应合并');
  st.undo(); eq(layer.cells[0], 0); eq(layer.cells[1], 0);
  st.redo(); eq(layer.cells[0], 1); eq(layer.cells[1], 2);
});

check('codec 四种编码往返', () => {
  const cells = Array.from({length: 32}, (_, i) => i + 1);
  for (const [enc, comp] of [['csv',null],['base64',null],['base64','gzip'],['base64','zlib']]) {
    const r = encodeData(cells, enc, comp);
    eq(r.compression, comp);
    const text = r.text;
    const el = new DOMParser().parseFromString(`<data encoding="${enc}"${comp?` compression="${comp}"`:''}>${text}</data>`,'application/xml').documentElement;
    const dec = decodeData(el, cells.length);
    eq(dec.cells.length, cells.length, `${enc}/${comp} 长度`);
    assert(dec.cells.every((v,i)=>v===cells[i]), `${enc}/${comp} 内容`);
  }
});

check('splitRefs 与 rename', () => {
  const refs = splitRefs('a,b，c; d');
  eq(refs.length, 4);
});

const golden1 = fs.readFileSync(path.join(ROOT, 'tests/golden_simple.tmx'), 'utf8');
const golden2 = fs.readFileSync(path.join(ROOT, 'tests/golden_full.tmx'), 'utf8');

function semantics(doc) {
  return JSON.stringify({
    w: doc.width, h: doc.height, tw: doc.tileW, th: doc.tileH,
    props: Object.entries(doc.properties.values).sort(),
    layers: doc.layers.map(l => ({
      name: l.name, kind: l.kind,
      cells: l instanceof TileLayer ? Array.from(l.cells) : null,
      objs: l instanceof ObjectLayer ? l.objects.map(o => [o.objectId, o.name, o.type, o.x, o.y, o.width, o.height, Object.entries(o.properties.values).sort()]) : null,
    })),
    tilesets: doc.tilesets.map(t => [t.firstGid, t.name, t.tileCount, t.imageSource]),
  });
}

for (const [name, text] of [['金样1 紧凑', golden1], ['金样2 完整', golden2]]) {
  check(`${name} 解析→序列化→再解析 语义一致`, () => {
    const d1 = parseTmx(text, { path: 'tests/golden.tmx' });
    const out = serializeTmx(d1);
    const d2 = parseTmx(out, { path: 'tests/golden.tmx' });
    eq(semantics(d2), semantics(d1));
    assert(out.includes('<?xml'), 'XML 声明丢失');
  });
}

check('金样2 私有 rwmap_layout 属性保留', () => {
  const d = parseTmx(golden2, { path: 'tests/golden.tmx' });
  assert(d.properties.has('rwmap_layout'), 'rwmap_layout 丢失');
  const out = serializeTmx(d);
  assert(out.includes('rwmap_layout'), '序列化后 rwmap_layout 丢失');
});

check('金样1 触发器连线属性可解析', () => {
  const d = parseTmx(golden1, { path: 'tests/golden.tmx' });
  const objs = d.allObjects();
  assert(objs.length === 5, `对象数 ${objs.length}`);
  const b1 = objs.find(o => o.properties.get('id') === 're_b1');
  assert(b1 && b1.properties.get('alsoActivate') === 're_check');
  const ol = d.objectLayers()[0];
  const before = ol.objects.map(o => o.clone());
  const after = ol.objects.map(o => o.clone());
  const target = after.find(o => o.properties.get('id') === 're_check');
  target.properties.set('id', 're_check2');
  const n = rewriteRefsOnRename(d, 're_check', 're_check2');
  assert(n >= 1, '重命名未重写引用');
});

check('绘制时自动地图：规则学习与过渡重算', () => {
  const { learnRules, computeAutomap, normalizeMarker } = core;
  const set = new TileLayer({ name: 'set', width: 3, height: 1 });
  const ground = new TileLayer({ name: 'Ground', width: 3, height: 1 });
  set.cells.set([1, 1, 1]); ground.cells.set([10, 20, 10]);
  const doc = { width: 3, height: 1, tileW: 20, tileH: 20, layers: [set, ground],
    tilesets: [{ firstGid: 1, count: 10 }], dirty: false };
  const model = learnRules(doc);
  assert(model.rules.size > 0, '未学到规则');
  ground.cells[1] = 0;
  const changes = computeAutomap(doc, model, [{ col: 1, row: 0 }]);
  const diffs = changes.get('Ground') || [];
  assert(diffs.some(([, , nv]) => nv === 20), '未重算过渡瓦片');
  eq(normalizeMarker(doc, 5), 1, '标记未归一到图集首格');
});

for (const [status, name, err] of results) {
  console.log(`[${status}] ${name}${err ? ' — ' + err : ''}`);
}
console.log(`\n结果: ${pass} PASS / ${fail} FAIL`);
process.exit(fail ? 1 : 0);
