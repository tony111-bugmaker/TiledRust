// TSX / tileset 解析与资源定位
import { Tileset, PropertyBag } from './document.js';

export function parseTilesetElement(elem, firstGid, baseDir = '', doc = null) {
  const ts = new Tileset({
    firstGid: parseInt(elem.getAttribute('firstgid') || '1', 10),
    name: elem.getAttribute('name') || '',
    source: elem.getAttribute('source') || '',
    tileW: parseInt(elem.getAttribute('tilewidth') || '20', 10),
    tileH: parseInt(elem.getAttribute('tileheight') || '20', 10),
    spacing: parseInt(elem.getAttribute('spacing') || '0', 10),
    margin: parseInt(elem.getAttribute('margin') || '0', 10),
    tileCount: parseInt(elem.getAttribute('tilecount') || '0', 10),
    columns: parseInt(elem.getAttribute('columns') || '0', 10),
    baseDir,
    xmlElement: elem,
  });
  const img = Array.from(elem.children).find(c => c.tagName === 'image');
  if (img) {
    ts.imageSource = img.getAttribute('source') || '';
    ts.imageW = parseInt(img.getAttribute('width') || '0', 10);
    ts.imageH = parseInt(img.getAttribute('height') || '0', 10);
    ts.trans = img.getAttribute('trans') || '';
    const data = Array.from(img.children).find(c => c.tagName === 'data');
    if (data && (data.getAttribute('encoding') || '') === 'base64') ts.embeddedPng = (data.textContent || '').trim();
  }
  for (const child of Array.from(elem.children)) {
    if (child.tagName === 'tile') {
      const id = parseInt(child.getAttribute('id') || '0', 10);
      const propsEl = Array.from(child.children).find(c => c.tagName === 'properties');
      if (propsEl) ts.tileProps.set(id, PropertyBag.fromElement(propsEl));
    } else if (child.tagName === 'properties') {
      ts.properties = PropertyBag.fromElement(child);
    }
  }
  if (!ts.tileCount && ts.imageW && ts.tileW) {
    const cols = ts.columns || Math.max(1, Math.floor(ts.imageW / (ts.tileW + ts.spacing)));
    const rows = Math.max(1, Math.floor(ts.imageH / (ts.tileH + ts.spacing)));
    ts.tileCount = cols * rows;
    ts.columns = cols;
  }
  return ts;
}

function joinPath(a, b) {
  if (!a) return b;
  if (!b) return a;
  if (/^[a-zA-Z]:/.test(b) || b.startsWith('/')) return b;
  return `${a.replace(/[\\/]+$/, '')}/${b.replace(/^[\\/]+/, '')}`;
}
function dirname(p) {
  const i = Math.max(p.lastIndexOf('/'), p.lastIndexOf('\\'));
  return i < 0 ? '' : p.slice(0, i);
}

export class ResourceResolver {
  constructor(tmxPath = '', opts = {}) {
    this.tmxPath = tmxPath;
    this.tmxDir = dirname(tmxPath);
    this.profile = opts.profile || null;
    this.assetBases = opts.assetBases || []; // 手机内置资源目录（相对 public/assets）
    this.imports = opts.imports || {};        // 用户导入的 path -> text/bytes
  }
  candidates(source, tsxDir = '') {
    const list = [];
    if (tsxDir) list.push(joinPath(tsxDir, source));
    list.push(joinPath(this.tmxDir, source));
    list.push(source);
    for (const base of this.assetBases) list.push(joinPath(base, source));
    for (const key of Object.keys(this.imports)) {
      if (key.endsWith('/' + source) || key === source) list.push(key);
    }
    return [...new Set(list)];
  }
  resolve(source, tsxDir = '') {
    if (!source) return null;
    for (const p of this.candidates(source, tsxDir)) if (p in this.imports) return p;
    return null;
  }
}

export function embeddedPngToUrl(base64) {
  if (!base64) return null;
  return `data:image/png;base64,${base64.replace(/\s+/g, '')}`;
}
