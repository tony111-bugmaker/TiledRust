// 节点图 ⇄ TMX 触发器对象层 双向转换
import { MapObject, PropertyBag, ObjectLayer } from '../core/document.js';
import { LINK_PROPS, TRIGGER_TYPES } from './state.js';
import { splitRefs as split, ensureUniqueTriggerId } from '../core/links.js';
import { ObjectCommand, snapshot } from '../core/commands.js';

export function graphFromDoc(doc) {
  const nodes = {}, edges = [];
  let seq = 1;
  const used = new Set();
  for (const layer of doc.objectLayers()) {
    for (const obj of layer.objects) {
      if (!TRIGGER_TYPES.includes(obj.type) && !obj.properties.has('id')) continue;
      const id = obj.properties.get('id') || obj.name || `n${seq++}`;
      const key = `n${seq++}`;
      const props = {};
      for (const [k, v] of obj.properties.entries()) {
        if (LINK_PROPS.includes(k)) {
          for (const to of split(v)) edges.push({ from: key, toRef: to, type: k });
        } else props[k] = v;
      }
      const idx = seq - 2; // seq 已自增
      nodes[key] = {
        key, type: obj.type || 'basic', name: obj.name || obj.type,
        x: 60 + (idx % 4) * 240, y: 60 + Math.floor(idx / 4) * 180,
        props, objectRef: obj, layerRef: layer, tmxId: id,
      };
      used.add(id);
    }
  }
  // 把 toRef 解析为 key
  const idToKey = new Map(Object.values(nodes).filter(n => n.tmxId).map(n => [n.tmxId, n.key]));
  for (const e of edges) {
    if (e.toRef) { e.to = idToKey.get(e.toRef) || e.toRef; delete e.toRef; }
  }
  return { nodes, edges, seq };
}

export function docFromGraph(doc, graph, undo, onDirty) {
  // 目标层：Triggers 或第一个对象层；没有则新建
  let layer = doc.layerByName('Triggers');
  if (!(layer instanceof ObjectLayer)) layer = doc.objectLayers()[0];
  if (!layer) {
    layer = new ObjectLayer({ name: 'Triggers' });
    doc.layers.push(layer);
  }
  const before = snapshot(layer);
  const oldObjects = [...layer.objects];
  const newObjects = [];
  const keyToId = new Map();

  for (const n of Object.values(graph.nodes)) {
    const id = n.props.id || n.tmxId || ensureUniqueTriggerId(doc, { properties: new PropertyBag(), name: n.name });
    keyToId.set(n.key, id);
    const obj = new MapObject({
      objectId: n.objectRef?.objectId || doc.allocateObjectId(),
      name: n.name || n.type,
      type: n.type,
      x: n.objectRef?.x || 0, y: n.objectRef?.y || 0,
      width: n.objectRef?.width || doc.tileW, height: n.objectRef?.height || doc.tileH,
      properties: new PropertyBag(),
      xmlElement: n.objectRef?.xmlElement || null,
    });
    for (const [k, v] of Object.entries(n.props)) obj.properties.set(k, v);
    obj.properties.set('id', id);
    // 连线写回 LINK_PROPS
    for (const prop of LINK_PROPS) {
      const targets = graph.edges.filter(e => e.from === n.key && e.type === prop)
        .map(e => keyToId.get(e.to) || e.to).filter(Boolean);
      if (targets.length) obj.properties.set(prop, targets.join(','));
    }
    newObjects.push(obj);
  }
  // 反向边（whenActivatedIds / deactivatedBy）也要写到目标对象上
  for (const e of graph.edges) {
    if (e.type === 'alsoActivate') continue;
    const target = newObjects.find(o => o.properties.get('id') === (keyToId.get(e.to) || e.to));
    if (!target) continue;
    const sid = keyToId.get(e.from) || e.from;
    const cur = split(target.properties.get(e.type) || '');
    if (!cur.includes(sid)) target.properties.set(e.type, [...cur, sid].join(','));
  }

  layer.objects = newObjects;
  layer.dirty = true; doc.dirty = true;
  if (undo) {
    undo.push(new ObjectCommand(layer, before, snapshot(layer), '节点图同步到地图', onDirty));
  } else {
    onDirty?.();
  }
  return { layer, count: newObjects.length, removed: oldObjects.length - newObjects.length };
}
