// 内存文档模型：与桌面 rwmap/document/* 语义对齐
import { GID_MASK, splitGid } from './gid.js';
import { Camera } from './geometry.js';

export class PropertyBag {
  constructor() { this.values = {}; this.types = {}; this.textProps = new Set(); }
  static fromElement(elem) {
    const bag = new PropertyBag();
    if (!elem) return bag;
    for (const node of Array.from(elem.children || [])) {
      if (node.nodeType !== 1 || node.tagName !== 'property') continue;
      const name = node.getAttribute('name') || '';
      const typ = node.getAttribute('type');
      if (typ) bag.types[name] = typ;
      if (node.hasAttribute('value')) bag.values[name] = node.getAttribute('value') || '';
      else { bag.values[name] = node.textContent || ''; bag.textProps.add(name); }
    }
    return bag;
  }
  get(name, def = undefined) { return name in this.values ? this.values[name] : def; }
  set(name, value, typ = null) {
    this.values[name] = String(value);
    if (typ) this.types[name] = typ; else delete this.types[name];
    return this;
  }
  entries() { return Object.entries(this.values); }
  has(name) { return name in this.values; }
  get size() { return Object.keys(this.values).length; }
  clone() {
    const b = new PropertyBag();
    b.values = { ...this.values };
    b.types = { ...this.types };
    b.textProps = new Set(this.textProps);
    return b;
  }
}

export class Layer {
  constructor(opts = {}) {
    this.name = opts.name || '';
    this.kind = opts.kind || 'tile';
    this.id = opts.id ?? null;
    this.opacity = opts.opacity ?? 1;
    this.visible = opts.visible !== false;
    this.locked = !!opts.locked;
    this.offsetX = opts.offsetX || 0;
    this.offsetY = opts.offsetY || 0;
    this.properties = opts.properties || new PropertyBag();
    this.xmlElement = opts.xmlElement || null;
    this.readonly = !!opts.readonly;
    this.note = opts.note || '';
  }
}

export class TileLayer extends Layer {
  constructor(opts = {}) {
    super({ ...opts, kind: 'tile' });
    this.width = opts.width || 0;
    this.height = opts.height || 0;
    this.cells = opts.cells || new Uint32Array(this.width * this.height);
    if (!(this.cells instanceof Uint32Array)) this.cells = Uint32Array.from(this.cells);
    this.encoding = opts.encoding ?? 'base64';
    this.compression = opts.compression ?? 'gzip';
    this.dataElement = opts.dataElement || null;
    this.dirty = false;
  }
  index(col, row) { return row * this.width + col; }
  inBounds(col, row) { return col >= 0 && col < this.width && row >= 0 && row < this.height; }
  get(col, row) { return this.cells[this.index(col, row)] >>> 0; }
  set(col, row, rawGid) {
    if (!this.inBounds(col, row)) return null;
    const idx = this.index(col, row);
    const old = this.cells[idx] >>> 0;
    this.cells[idx] = (rawGid >>> 0);
    this.dirty = true;
    return old;
  }
  rawCells() { return Array.from(this.cells); }
}

export class MapObject {
  constructor(opts = {}) {
    this.objectId = opts.objectId || 0;
    this.name = opts.name || '';
    this.type = opts.type || '';
    this.gid = opts.gid || 0;
    this.x = opts.x || 0;
    this.y = opts.y || 0;
    this.width = opts.width || 0;
    this.height = opts.height || 0;
    this.rotation = opts.rotation || 0;
    this.visible = opts.visible !== false;
    this.properties = opts.properties || new PropertyBag();
    this.xmlElement = opts.xmlElement || null;
    this.shape = opts.shape || 'rect';
    this.points = opts.points || [];
    this.text = opts.text || '';
    this.textStyle = opts.textStyle || {};
    this.imageSource = opts.imageSource || '';
    this.imageFlipH = !!opts.imageFlipH;
    this.imageFlipV = !!opts.imageFlipV;
    this.template = opts.template || '';
  }
  get label() { return this.name || this.type || `#${this.objectId}`; }
  get triggerId() { return this.properties.get('id') || ''; }
  bounds(tileW = 20, tileH = 20) {
    if (this.shape === 'point') return { x: this.x - 6, y: this.y - 6, w: 12, h: 12 };
    if ((this.shape === 'polygon' || this.shape === 'polyline') && this.points.length) {
      const xs = this.points.map(p => p[0]);
      const ys = this.points.map(p => p[1]);
      const x0 = Math.min(...xs), y0 = Math.min(...ys);
      return { x: this.x + x0, y: this.y + y0, w: Math.max(Math.max(...xs) - x0, 4), h: Math.max(Math.max(...ys) - y0, 4) };
    }
    return { x: this.x, y: this.y, w: this.width || tileW, h: this.height || tileH };
  }
  clone() {
    return new MapObject({
      ...this,
      properties: this.properties.clone(),
      points: this.points.map(p => [...p]),
      textStyle: { ...this.textStyle },
      xmlElement: this.xmlElement,
    });
  }
}

export class ObjectLayer extends Layer {
  constructor(opts = {}) {
    super({ ...opts, kind: 'object' });
    this.objects = opts.objects || [];
    this.dirty = false;
  }
}

export class Tileset {
  constructor(opts = {}) {
    this.firstGid = opts.firstGid || 1;
    this.name = opts.name || '';
    this.source = opts.source || '';
    this.tileW = opts.tileW || 20;
    this.tileH = opts.tileH || 20;
    this.spacing = opts.spacing || 0;
    this.margin = opts.margin || 0;
    this.tileCount = opts.tileCount || 0;
    this.columns = opts.columns || 0;
    this.imageSource = opts.imageSource || '';
    this.imageW = opts.imageW || 0;
    this.imageH = opts.imageH || 0;
    this.trans = opts.trans || '';
    this.embeddedPng = opts.embeddedPng || null; // base64 字符串
    this.tileProps = opts.tileProps || new Map(); // localId -> PropertyBag
    this.properties = opts.properties || new PropertyBag();
    this.baseDir = opts.baseDir || '';
    this.xmlElement = opts.xmlElement || null;
    this.sourcePath = opts.sourcePath || '';
  }
  get count() { return this.tileCount || (this.columns ? Math.ceil((this.imageW / this.tileW) * (this.imageH / this.tileH)) : 0); }
  get lastGid() { return this.firstGid + this.count - 1; }
  get isExternal() { return !!this.source; }
  get isEmbeddedImage() { return !!this.embeddedPng; }
  propsFor(localId) { return this.tileProps.get(localId) || null; }
}

export class MapDocument {
  constructor(opts = {}) {
    this.path = opts.path || '';
    this.xmlDoc = opts.xmlDoc || null; // DOMParser 结果，保真写回
    this.root = opts.root || null;
    this.width = opts.width || 0;
    this.height = opts.height || 0;
    this.tileW = opts.tileW || 20;
    this.tileH = opts.tileH || 20;
    this.orientation = opts.orientation || 'orthogonal';
    this.renderOrder = opts.renderOrder || 'right-down';
    this.version = opts.version || '';
    this.tiledVersion = opts.tiledVersion || '';
    this.nextObjectId = opts.nextObjectId || 1;
    this.infinite = !!opts.infinite;
    this.tilesets = opts.tilesets || [];
    this.layers = opts.layers || [];
    this.properties = opts.properties || new PropertyBag();
    this.dirty = false;
    this._firstGids = [];
    this.rebuildIndex();
  }
  rebuildIndex() {
    this.tilesets.sort((a, b) => a.firstGid - b.firstGid);
    this._firstGids = this.tilesets.map(t => t.firstGid);
  }
  tilesetForGid(rawGid) {
    const { gid } = splitGid(rawGid);
    if (!this._firstGids.length) this.rebuildIndex();
    let i = 0;
    while (i < this._firstGids.length && this._firstGids[i] <= gid) i++;
    i--;
    if (i < 0) return null;
    const ts = this.tilesets[i];
    return gid <= ts.lastGid ? ts : null;
  }
  localTile(rawGid) {
    const ts = this.tilesetForGid(rawGid);
    if (!ts) return null;
    return { tileset: ts, localId: splitGid(rawGid).gid - ts.firstGid };
  }
  tileLayers() { return this.layers.filter(l => l instanceof TileLayer); }
  objectLayers() { return this.layers.filter(l => l instanceof ObjectLayer); }
  layerByName(name) { return this.layers.find(l => l.name === name) || null; }
  setCell(layer, col, row, rawGid) {
    const old = layer.set(col, row, rawGid);
    if (old !== null && old !== (rawGid >>> 0)) this.dirty = true;
    return old;
  }
  allObjects() { return this.objectLayers().flatMap(l => l.objects); }
  stats() {
    const tl = this.tileLayers();
    let flips = 0;
    for (const l of tl) for (const c of l.cells) if ((c >>> 0) & 0xf0000000) flips++;
    return {
      size: `${this.width}x${this.height}`,
      tile: `${this.tileW}x${this.tileH}`,
      layers: this.layers.map(l => ({ name: l.name, kind: l.kind })),
      tilesets: this.tilesets.length,
      tileCells: tl.reduce((s, l) => s + l.cells.length, 0),
      flippedGids: flips,
      objects: this.allObjects().length,
    };
  }
  worldRect() { return { x: 0, y: 0, w: this.width * this.tileW, h: this.height * this.tileH }; }
  makeCamera() { return new Camera(1, 0, 0, this.tileW, this.tileH); }
  allocateObjectId() { return this.nextObjectId++; }
}
