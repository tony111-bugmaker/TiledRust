// 触发器连线属性：与桌面 document/link_refs.py + trigger_graph.html 一致
export const LINK_PROPS = ['alsoActivate', 'whenActivatedIds', 'deactivatedBy'];

export function splitRefs(raw) {
  if (!raw) return [];
  return String(raw).split(/[,，;；\s]+/).map(s => s.trim()).filter(Boolean);
}

export function refName(token) {
  const s = String(token || '').trim();
  return s || '';
}

export function parseRefs(obj) {
  const out = [];
  if (!obj || !obj.properties) return out;
  for (const prop of LINK_PROPS) {
    for (const ref of splitRefs(obj.properties.get(prop))) out.push({ type: prop, to: ref });
  }
  return out;
}

export function stableRef(doc, obj) {
  if (!obj) return '';
  const id = obj.properties?.get('id');
  if (id) return String(id);
  if (obj.name) return String(obj.name);
  return String(obj.objectId || '');
}

export function ensureUniqueTriggerId(doc, obj, used = null) {
  const set = used || new Set(doc.allObjects().map(o => o.properties?.get('id')).filter(Boolean).map(String));
  let id = obj.properties?.get('id') ? String(obj.properties.get('id')) : '';
  if (!id) {
    const base = (obj.name || obj.type || 'trg').replace(/[^\w\u4e00-\u9fa5]/g, '_').slice(0, 16) || 'trg';
    id = base;
    let n = 2;
    while (set.has(id)) id = `${base}_${n++}`;
    obj.properties.set('id', id);
  }
  set.add(id);
  return id;
}

export function rewriteRefsOnRename(doc, oldId, newId) {
  if (!oldId || !newId || oldId === newId) return 0;
  let n = 0;
  const rx = new RegExp(`\\b${oldId.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\b`, 'g');
  for (const obj of doc.allObjects()) {
    for (const prop of LINK_PROPS) {
      const v = obj.properties?.get(prop);
      if (!v || !rx.test(v)) continue;
      rx.lastIndex = 0;
      obj.properties.set(prop, v.replace(rx, newId));
      n++;
    }
  }
  return n;
}

export function clearRefsTo(doc, id) {
  let n = 0;
  for (const obj of doc.allObjects()) {
    for (const prop of LINK_PROPS) {
      const v = obj.properties?.get(prop);
      if (!v) continue;
      const rest = splitRefs(v).filter(x => x !== id);
      if (rest.length !== splitRefs(v).length) {
        if (rest.length) obj.properties.set(prop, rest.join(','));
        else delete obj.properties.values[prop];
        n++;
      }
    }
  }
  return n;
}
