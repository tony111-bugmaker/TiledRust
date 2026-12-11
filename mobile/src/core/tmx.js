// TMX 保真读写：DOMParser + XMLSerializer，定点增删改，不动无关节点
import { MapDocument, TileLayer, ObjectLayer, MapObject, PropertyBag, Tileset } from './document.js';
import { decodeData, encodeData } from './codec.js';
import { parseTilesetElement, ResourceResolver } from './tileset.js';

function parseXml(text) {
  if (typeof DOMParser !== 'undefined') {
    return new DOMParser().parseFromString(text, 'application/xml');
  }
  // Node 自测环境：由 @xmldom/xmldom 注入 globalThis.DOMParser
  if (globalThis.DOMParser) return new globalThis.DOMParser().parseFromString(text, 'application/xml');
  throw new Error('缺少 DOMParser（浏览器或 @xmldom/xmldom）');
}

function serializeXml(doc) {
  if (typeof XMLSerializer !== 'undefined') return new XMLSerializer().serializeToString(doc);
  if (globalThis.XMLSerializer) return new globalThis.XMLSerializer().serializeToString(doc);
  throw new Error('缺少 XMLSerializer');
}

function num(el, name, def = 0) {
  const v = el?.getAttribute?.(name);
  return v == null ? def : (parseInt(v, 10) || 0);
}
function floatNum(el, name, def = 0) {
  const v = el?.getAttribute?.(name);
  return v == null ? def : (parseFloat(v) || 0);
}
function boolAttr(el, name, def = true) {
  const v = el?.getAttribute?.(name);
  if (v == null) return def;
  return v === '1' || v === 'true';
}

export function parseTmx(text, opts = {}) {
  const xdoc = parseXml(text);
  const root = xdoc.documentElement;
  if (!root || root.tagName !== 'map') throw new Error('不是有效的 TMX 文件（根元素不是 map）');
  const doc = new MapDocument({
    path: opts.path || '',
    xmlDoc: xdoc,
    root,
    width: num(root, 'width'), height: num(root, 'height'),
    tileW: num(root, 'tilewidth', 20), tileH: num(root, 'tileheight', 20),
    orientation: root.getAttribute('orientation') || 'orthogonal',
    renderOrder: root.getAttribute('renderorder') || 'right-down',
    version: root.getAttribute('version') || '',
    tiledVersion: root.getAttribute('tiledversion') || '',
    nextObjectId: num(root, 'nextobjectid', 1),
    infinite: boolAttr(root, 'infinite', false),
    resolver: opts.resolver || new ResourceResolver(opts.path || ''),
  });

  const mapPropsEl = Array.from(root.children).find(c => c.tagName === 'properties');
  doc.properties = PropertyBag.fromElement(mapPropsEl);

  const tsxDir = (opts.path || '').replace(/[\\/][^\\/]*$/, '');
  for (const child of Array.from(root.children)) {
    if (child.tagName === 'tileset') {
      const firstGid = num(child, 'firstgid', 1);
      const source = child.getAttribute('source') || '';
      if (source && opts.resolver) {
        const resolved = opts.resolver.resolve(source, tsxDir);
        if (resolved && opts.resolver.imports?.[resolved]) {
          const sub = parseXml(opts.resolver.imports[resolved]);
          const el = sub.documentElement;
          if (el?.tagName === 'tileset') {
            const ts = parseTilesetElement(el, firstGid, dirnameOf(resolved), doc);
            ts.source = source; ts.sourcePath = resolved;
            doc.tilesets.push(ts);
            continue;
          }
        }
      }
      doc.tilesets.push(parseTilesetElement(child, firstGid, tsxDir, doc));
    }
  }
  doc.rebuildIndex();

  for (const child of Array.from(root.children)) {
    if (child.tagName === 'layer') {
      const dataEl = Array.from(child.children).find(c => c.tagName === 'data');
      const w = num(child, 'width', doc.width), h = num(child, 'height', doc.height);
      let cells = new Uint32Array(w * h);
      let encoding = null, compression = null;
      if (dataEl) {
        const dec = decodeData(dataEl, w * h);
        cells = Uint32Array.from(dec.cells);
        encoding = dec.encoding; compression = dec.compression;
      }
      const propsEl = Array.from(child.children).find(c => c.tagName === 'properties');
      doc.layers.push(new TileLayer({
        name: child.getAttribute('name') || '',
        id: num(child, 'id', 0) || null,
        opacity: floatNum(child, 'opacity', 1),
        visible: boolAttr(child, 'visible', true),
        locked: boolAttr(child, 'locked', false),
        offsetX: floatNum(child, 'offsetx'), offsetY: floatNum(child, 'offsety'),
        properties: PropertyBag.fromElement(propsEl),
        xmlElement: child, dataElement: dataEl,
        width: w, height: h, cells, encoding, compression,
      }));
    } else if (child.tagName === 'objectgroup') {
      const propsEl = Array.from(child.children).find(c => c.tagName === 'properties');
      const objs = [];
      for (const o of Array.from(child.children)) {
        if (o.tagName !== 'object') continue;
        objs.push(parseObject(o));
      }
      doc.layers.push(new ObjectLayer({
        name: child.getAttribute('name') || '',
        id: num(child, 'id', 0) || null,
        opacity: floatNum(child, 'opacity', 1),
        visible: boolAttr(child, 'visible', true),
        locked: boolAttr(child, 'locked', false),
        offsetX: floatNum(child, 'offsetx'), offsetY: floatNum(child, 'offsety'),
        properties: PropertyBag.fromElement(propsEl),
        xmlElement: child, objects: objs,
      }));
    }
  }
  return doc;
}

function dirnameOf(p) { const i = Math.max(p.lastIndexOf('/'), p.lastIndexOf('\\')); return i < 0 ? '' : p.slice(0, i); }

function parseObject(el) {
  const propsEl = Array.from(el.children).find(c => c.tagName === 'properties');
  let shape = 'rect';
  let points = [];
  let text = '', textStyle = {};
  if (Array.from(el.children).some(c => c.tagName === 'ellipse')) shape = 'ellipse';
  if (Array.from(el.children).some(c => c.tagName === 'point')) shape = 'point';
  const poly = Array.from(el.children).find(c => c.tagName === 'polygon' || c.tagName === 'polyline');
  if (poly) {
    shape = poly.tagName === 'polygon' ? 'polygon' : 'polyline';
    points = (poly.getAttribute('points') || '').trim().split(/\s+/).filter(Boolean).map(p => {
      const [x, y] = p.split(',').map(Number); return [x || 0, y || 0];
    });
  }
  const textEl = Array.from(el.children).find(c => c.tagName === 'text');
  if (textEl) {
    shape = 'text'; text = textEl.textContent || '';
    for (const k of ['fontfamily', 'pixelsize', 'color', 'bold', 'italic', 'halign', 'valign', 'wrap']) {
      const v = textEl.getAttribute(k); if (v != null) textStyle[k] = v;
    }
  }
  const imageEl = Array.from(el.children).find(c => c.tagName === 'image');
  if (imageEl) shape = 'image';

  return new MapObject({
    objectId: num(el, 'id'), name: el.getAttribute('name') || '', type: el.getAttribute('type') || '',
    gid: num(el, 'gid'), x: floatNum(el, 'x'), y: floatNum(el, 'y'),
    width: floatNum(el, 'width'), height: floatNum(el, 'height'), rotation: floatNum(el, 'rotation'),
    visible: boolAttr(el, 'visible', true),
    properties: PropertyBag.fromElement(propsEl), xmlElement: el,
    shape, points, text, textStyle,
    imageSource: imageEl?.getAttribute('source') || '',
    template: el.getAttribute('template') || '',
  });
}

// 新建空白文档：自带 XML 树与一个 Ground 图层
export function createBlankDocument(width = 40, height = 30, tileW = 20, tileH = 20) {
  const cells = new Uint32Array(width * height);
  const enc = encodeData(cells, 'base64', 'gzip');
  const text = `<?xml version="1.0" encoding="UTF-8"?>\n<map version="1.10" tiledversion="1.10.2" orientation="orthogonal" renderorder="right-down" width="${width}" height="${height}" tilewidth="${tileW}" tileheight="${tileH}" nextobjectid="1"><layer name="Ground" width="${width}" height="${height}"><data encoding="base64" compression="gzip">${enc.text}</data></layer><objectgroup name="Triggers"></objectgroup></map>`;
  const doc = parseTmx(text, { path: '新地图.tmx' });
  doc.path = '新地图.tmx';
  return doc;
}

function setOrRemove(el, name, value) {
  if (value == null || value === '') el.removeAttribute(name);
  else el.setAttribute(name, String(value));
}

export function serializeTmx(doc) {
  if (!doc.xmlDoc || !doc.root) throw new Error('文档没有原始 XML 树，无法保真写回');
  const root = doc.root;
  root.setAttribute('width', String(doc.width));
  root.setAttribute('height', String(doc.height));
  root.setAttribute('tilewidth', String(doc.tileW));
  root.setAttribute('tileheight', String(doc.tileH));
  setOrRemove(root, 'nextobjectid', doc.nextObjectId);

  // 图层定点写回：只更新 <data> 文本与 dirty 对象的属性
  const layerEls = Array.from(root.children).filter(c => c.tagName === 'layer' || c.tagName === 'objectgroup');
  for (const layer of doc.layers) {
    const el = layer.xmlElement;
    if (!el) continue;
    setOrRemove(el, 'name', layer.name);
    setOrRemove(el, 'visible', layer.visible ? '1' : '0');
    if (layer instanceof TileLayer && layer.dirty && layer.dataElement) {
      const enc = encodeData(layer.cells, layer.encoding || 'base64', layer.compression || 'gzip');
      layer.dataElement.textContent = enc.text;
      if (enc.compression !== layer.compression) {
        layer.compression = enc.compression;
        if (enc.compression) layer.dataElement.setAttribute('compression', enc.compression);
        else layer.dataElement.removeAttribute('compression');
      }
      layer.dirty = false;
    }
    if (layer instanceof ObjectLayer && layer.dirty) {
      // 属性改动回写：按 objectId 匹配原元素；新增对象 append
      for (const obj of layer.objects) {
        let oel = obj.xmlElement;
        if (!oel) {
          const owner = xdocOf(doc);
          oel = owner.createElement('object');
          el.appendChild(oel);
          obj.xmlElement = oel;
        }
        setOrRemove(oel, 'id', obj.objectId);
        setOrRemove(oel, 'name', obj.name);
        setOrRemove(oel, 'type', obj.type);
        setOrRemove(oel, 'x', obj.x);
        setOrRemove(oel, 'y', obj.y);
        setOrRemove(oel, 'width', obj.width);
        setOrRemove(oel, 'height', obj.height);
        setOrRemove(oel, 'visible', obj.visible ? '1' : '0');
        writeProperties(ownerDoc(doc), oel, obj.properties);
      }
      layer.dirty = false;
    }
  }
  // 序列化本身不代表已写盘：dirty 由 saveMap 成功后清除
  return serializeXml(doc.xmlDoc);
}

function xdocOf(doc) { return doc.xmlDoc; }
function ownerDoc(doc) { return doc.xmlDoc; }

export function writeProperties(xdoc, parent, bag) {
  let propsEl = Array.from(parent.children).find(c => c.tagName === 'properties');
  if (!bag.size) {
    if (propsEl) parent.removeChild(propsEl);
    return;
  }
  if (!propsEl) { propsEl = xdoc.createElement('properties'); parent.appendChild(propsEl); }
  const existing = new Map(Array.from(propsEl.children).filter(n => n.tagName === 'property')
    .map(n => [n.getAttribute('name'), n]));
  for (const [name, value] of bag.entries()) {
    let node = existing.get(name);
    if (!node) {
      node = xdoc.createElement('property');
      node.setAttribute('name', name);
      propsEl.appendChild(node);
    }
    const typ = bag.types[name];
    if (typ) node.setAttribute('type', typ); else node.removeAttribute('type');
    if (bag.textProps.has(name)) { node.removeAttribute('value'); node.textContent = value; }
    else { node.setAttribute('value', value); }
    existing.delete(name);
  }
  for (const node of existing.values()) propsEl.removeChild(node);
}
