// 绘制循环：地图图层 → 选区/框选 → 控件 → 小地图。脏标记驱动。
import { T } from './theme.js';
import { TileLayer, ObjectLayer } from '../core/document.js';

export class Renderer {
  constructor(canvas, layout, state) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d', { alpha: false });
    this.layout = layout;
    this.state = state;
    this.dirty = true;
    this.tileCache = new Map(); // localId+ts -> ImageBitmap / HTMLImageElement
    this._last = 0;
  }

  markDirty() { this.dirty = true; }

  resize(w, h, dpr) {
    const pw = Math.round(w * dpr), ph = Math.round(h * dpr);
    if (this.canvas.width !== pw || this.canvas.height !== ph) {
      this.canvas.width = pw; this.canvas.height = ph;
    }
    this.canvas.style.width = w + 'px';
    this.canvas.style.height = h + 'px';
    this.markDirty();
  }

  start() {
    const loop = (ts) => {
      if (this.dirty || ts - this._last > 500) {
        this.draw();
        this.dirty = false;
        this._last = ts;
      }
      requestAnimationFrame(loop);
    };
    requestAnimationFrame(loop);
  }

  draw() {
    const ctx = this.ctx, dpr = this.layout.dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    // 像素风地图：关闭双线性降采样，避免低缩放下瓦片糊成彩色噪点
    ctx.imageSmoothingEnabled = false;
    ctx.fillStyle = T.canvasBg;
    ctx.fillRect(0, 0, this.layout.w, this.layout.h);
    const doc = this.state.doc;
    if (!doc) { this.drawEmpty(); return; }

    this.drawMap(ctx, doc);
    this.drawOverlays(ctx, doc);
    this.drawControls(ctx);
    if (this.layout.landscape) this.drawMinimap(ctx, doc);
    this.drawStatus(ctx);
  }

  drawEmpty() {
    const ctx = this.ctx;
    ctx.fillStyle = T.textDim;
    ctx.font = '14px system-ui, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText('点「打开」载入 TMX 地图，或点「菜单」新建空白图', this.layout.w / 2, this.layout.h / 2);
    ctx.textAlign = 'left';
    this.drawControls(ctx);
  }

  drawMap(ctx, doc) {
    const cam = this.state.camera, tw = doc.tileW, th = doc.tileH;
    const vw = this.layout.w, vh = this.layout.h;
    // 视口裁剪：只画可见格
    const tl = cam.toWorld(0, 0), br = cam.toWorld(vw, vh);
    const c0 = Math.max(0, Math.floor(tl.x / tw)), r0 = Math.max(0, Math.floor(tl.y / th));
    const c1 = Math.min(doc.width - 1, Math.ceil(br.x / tw)), r1 = Math.min(doc.height - 1, Math.ceil(br.y / th));
    const cs = tw * cam.scale, rs = th * cam.scale;
    // 极低缩放抽层采样：让每格至少约 2px，避免 4 万次 drawImage 拖慢真机
    const step = cs < 2 ? Math.max(1, Math.floor(2 / cs)) : 1;
    const dcs = cs * step, drs = rs * step;

    for (const layer of doc.layers) {
      if (!layer.visible) continue;
      ctx.globalAlpha = layer.opacity ?? 1;
      if (layer instanceof TileLayer) {
        for (let r = r0; r <= r1; r += step) {
          for (let c = c0; c <= c1; c += step) {
            const raw = layer.get(c, r);
            if (!raw) continue;
            const p = cam.cellToScreen(c, r);
            // 对齐整数像素：相邻格既不留缝也不半透明重叠
            const x0 = Math.floor(p.x), y0 = Math.floor(p.y);
            const w = Math.max(1, Math.round(p.x + dcs) - x0);
            const h = Math.max(1, Math.round(p.y + drs) - y0);
            const img = this.tileImage(doc, raw);
            if (img) ctx.drawImage(img, x0, y0, w, h);
            else {
              ctx.fillStyle = '#39434d';
              ctx.fillRect(x0, y0, w, h);
            }
          }
        }
      } else if (layer instanceof ObjectLayer) {
        for (const o of layer.objects) {
          if (!o.visible) continue;
          const b = o.bounds(tw, th);
          const p = cam.toScreen(b.x, b.y);
          const w = b.w * cam.scale, h = b.h * cam.scale;
          if (p.x > vw || p.y > vh || p.x + w < 0 || p.y + h < 0) continue;
          const sel = this.state.selected && this.state.selected.object === o;
          ctx.lineWidth = sel ? 2 : 1;
          ctx.strokeStyle = sel ? T.sel : (o.shape === 'point' ? T.accent : '#5c7a92');
          ctx.fillStyle = sel ? T.selFill : 'rgba(80,140,190,0.12)';
          if (o.shape === 'ellipse') {
            ctx.beginPath(); ctx.ellipse(p.x + w/2, p.y + h/2, w/2, h/2, 0, 0, Math.PI*2);
            ctx.fill(); ctx.stroke();
          } else if (o.shape === 'point') {
            ctx.beginPath(); ctx.arc(p.x + w/2, p.y + h/2, Math.max(4, w/2), 0, Math.PI*2);
            ctx.fill(); ctx.stroke();
          } else {
            ctx.fillRect(p.x, p.y, w, h); ctx.strokeRect(p.x, p.y, w, h);
          }
        }
      }
      ctx.globalAlpha = 1;
    }
  }

  tileImage(doc, rawGid) {
    const hit = doc.localTile(rawGid);
    if (!hit) return null;
    const { tileset, localId } = hit;
    const key = `${tileset.name}:${tileset.imageSource}:${localId}`;
    if (this.tileCache.has(key)) return this.tileCache.get(key);
    const img = this.tileImageRaw(tileset, localId);
    if (img) this.tileCache.set(key, img);
    return img || null;
  }

  // 图块图片：优先用户导入的外链 PNG → 内嵌 PNG → 稳定色块占位
  tileImageRaw(tileset, localId) {
    const tw = tileset.tileW || 20, th = tileset.tileH || 20;
    const srcBase = (tileset.imageSource || '').split(/[\\/]/).pop().toLowerCase();
    const external = srcBase && this.state.tileImages?.[srcBase];
    if (external) {
      let atlas = this._atlases?.[srcBase];
      if (!atlas) {
        this._atlases = this._atlases || {};
        const dkey = `ext:${srcBase}`;
        if (!this._decoding?.has(dkey)) {
          this._decoding = this._decoding || new Set();
          this._decoding.add(dkey);
          const img = new Image();
          img.onload = () => { this._atlases[srcBase] = img; this.markDirty(); };
          img.onerror = () => { this._decoding.delete(dkey); };
          img.src = external;
        }
        return null;
      }
      const key = `${dkey}:${localId}`;
      if (!this.tileCache.has(key)) this.tileCache.set(key, this.sliceAtlas(atlas, tileset, localId, tw, th));
      return this.tileCache.get(key);
    }
    if (tileset.embeddedPng) {
      const key = `png:${tileset.name}:${localId}`;
      if (this.tileCache.has(key)) return this.tileCache.get(key);
      const dkey = `png:${tileset.name}`;
      if (!this._decoding?.has(dkey)) {
        this._decoding = this._decoding || new Set();
        this._decoding.add(dkey);
        const img = new Image();
        img.onload = () => { this._atlases = this._atlases || {}; this._atlases[dkey] = img; this.markDirty(); };
        img.onerror = () => { this._decoding.delete(dkey); };
        img.src = `data:image/png;base64,${tileset.embeddedPng.replace(/\s+/g,'')}`;
      }
      const atlas = this._atlases?.[dkey];
      if (atlas) this.tileCache.set(key, this.sliceAtlas(atlas, tileset, localId, tw, th));
      return this.tileCache.get(key) || null;
    }
    // 无图片资源：用 tileset 名生成稳定色块，方便辨认地形
    const key = `ph:${tileset.name}:${localId}`;
    if (this.tileCache.has(key)) return this.tileCache.get(key);
    let h = 0;
    for (const ch of tileset.name + localId) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
    const cv = document.createElement('canvas');
    cv.width = tw; cv.height = th;
    const cx = cv.getContext('2d');
    cx.fillStyle = `hsl(${h % 360},28%,${32 + (h % 5) * 5}%)`;
    cx.fillRect(0, 0, tw, th);
    cx.strokeStyle = 'rgba(255,255,255,0.08)';
    cx.strokeRect(0.5, 0.5, tw - 1, th - 1);
    this.tileCache.set(key, cv);
    return cv;
  }

  // 按 columns / margin / spacing 从图集切出单格
  sliceAtlas(img, tileset, localId, tw, th) {
    const cv = document.createElement('canvas');
    cv.width = tw; cv.height = th;
    const cx = cv.getContext('2d');
    const margin = tileset.margin || 0, spacing = tileset.spacing || 0;
    const cols = tileset.columns || Math.max(1, Math.floor((img.width - margin * 2 + spacing) / (tw + spacing)));
    const sx = margin + (localId % cols) * (tw + spacing);
    const sy = margin + Math.floor(localId / cols) * (th + spacing);
    cx.drawImage(img, sx, sy, tw, th, 0, 0, tw, th);
    return cv;
  }

  setTileImages(map) {
    this.state.tileImages = map || {};
    this._atlases = {};
    this._decoding = new Set();
    this.clearTileCache();
  }

  drawOverlays(ctx, doc) {
    const cam = this.state.camera;
    // 画笔高亮格
    if (this.state.tool === 'brush' || this.state.tool === 'eraser' || this.state.tool === 'fill') {
      const cell = this.state.hoverCell;
      if (cell) {
        const p = cam.cellToScreen(cell.col, cell.row);
        const x0 = Math.floor(p.x), y0 = Math.floor(p.y);
        const w = Math.max(1, Math.round(p.x + doc.tileW * cam.scale) - x0);
        const h = Math.max(1, Math.round(p.y + doc.tileH * cam.scale) - y0);
        // 画笔：半透明预览当前瓦片（对齐桌面 TileStampPreviewItem）
        if (this.state.tool === 'brush') {
          const img = this.tileImage(doc, this.state.brushGid);
          if (img) {
            ctx.globalAlpha = 0.55;
            ctx.drawImage(img, x0, y0, w, h);
            ctx.globalAlpha = 1;
          }
        }
        ctx.strokeStyle = T.tileSel; ctx.lineWidth = 2;
        ctx.strokeRect(x0 + 1, y0 + 1, Math.max(1, w - 2), Math.max(1, h - 2));
      }
    }
    // 框选矩形（锚定世界坐标）
    if (this.state.marquee) {
      const m = this.state.marquee;
      const a = cam.toScreen(m.x, m.y), b = cam.toScreen(m.x + m.w, m.y + m.h);
      ctx.fillStyle = T.selFill;
      ctx.strokeStyle = T.sel; ctx.lineWidth = 1.5;
      ctx.fillRect(a.x, a.y, b.x - a.x, b.y - a.y);
      ctx.strokeRect(a.x, a.y, b.x - a.x, b.y - a.y);
      if (m.count != null) {
        ctx.fillStyle = T.sel; ctx.font = '12px system-ui,sans-serif';
        ctx.fillText(`${m.count}`, a.x + 4, a.y + 16);
      }
    }
  }

  drawControls(ctx) {
    const L = this.layout;
    for (const c of L.all()) {
      const r = L.rect(c.id);
      if (!r) continue;
      const active = (c.tool && this.state.tool === c.tool) || this.state.activeControl === c.id;
      ctx.fillStyle = active ? T.toolActive : T.tool;
      this.roundRect(ctx, r.x, r.y, r.w, r.h, Math.min(8, r.h * 0.22));
      ctx.fill();
      ctx.strokeStyle = active ? '#8ec5ff' : T.border;
      ctx.lineWidth = 0.8; ctx.stroke();
      ctx.fillStyle = active ? '#fff' : T.toolText;
      const fs = Math.max(11, Math.min(14, r.h * 0.32));
      ctx.font = `${fs}px system-ui,sans-serif`;
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText(c.label, r.x + r.w/2, r.y + r.h/2);
    }
    ctx.textAlign = 'left'; ctx.textBaseline = 'alphabetic';
  }

  drawMinimap(ctx, doc) {
    const L = this.layout;
    // 坐标已是 CSS px（draw() 里 setTransform(dpr)），不能再乘 dpr
    const x = L.insets.left + 14, y = L.h - L.insets.bottom - 132;
    const w = 108, h = 108;
    ctx.fillStyle = T.minimapBg; ctx.fillRect(x, y, w, h);
    ctx.strokeStyle = T.border; ctx.lineWidth = 1; ctx.strokeRect(x, y, w, h);
    ctx.save();
    ctx.beginPath(); ctx.rect(x, y, w, h); ctx.clip();
    const sx = w / (doc.width * doc.tileW), sy = h / (doc.height * doc.tileH);
    const layer = doc.tileLayers()[0];
    if (layer) {
      const step = Math.max(1, Math.floor(doc.width / 90));
      ctx.fillStyle = '#4b5d6c';
      for (let r = 0; r < doc.height; r += step) for (let c = 0; c < doc.width; c += step) {
        if (!layer.get(c, r)) continue;
        ctx.fillRect(x + c * doc.tileW * sx, y + r * doc.tileH * sy, Math.max(1, doc.tileW*sx), Math.max(1, doc.tileH*sy));
      }
    }
    // 视口框
    const tl = this.state.camera.toWorld(0, 0), br = this.state.camera.toWorld(L.w, L.h);
    ctx.strokeStyle = T.sel; ctx.lineWidth = 1;
    ctx.strokeRect(x + tl.x*sx, y + tl.y*sy, (br.x-tl.x)*sx, (br.y-tl.y)*sy);
    ctx.restore();
  }

  drawStatus(ctx) {
    const L = this.layout;
    const doc = this.state.doc;
    const parts = [];
    if (doc) parts.push(`${doc.width}×${doc.height}`, `缩放 ${(this.state.camera.scale*100).toFixed(0)}%`, doc.dirty ? '已修改' : '已保存');
    if (this.state.status) parts.push(this.state.status);
    if (!parts.length) return;
    ctx.fillStyle = 'rgba(0,0,0,0.55)';
    const fs = 11; ctx.font = `${fs}px monospace`;
    const text = parts.join(' · ');
    const w = ctx.measureText(text).width + 12;
    ctx.fillRect(L.insets.left + 6, L.h - L.insets.bottom - 20, w, 18);
    ctx.fillStyle = T.textDim;
    ctx.fillText(text, L.insets.left + 12, L.h - L.insets.bottom - 7);
  }

  roundRect(ctx, x, y, w, h, r) {
    r = Math.min(r, w/2, h/2);
    ctx.beginPath();
    ctx.moveTo(x+r, y); ctx.arcTo(x+w, y, x+w, y+h, r);
    ctx.arcTo(x+w, y+h, x, y+h, r); ctx.arcTo(x, y+h, x, y, r);
    ctx.arcTo(x, y, x+w, y, r); ctx.closePath();
  }

  clearTileCache() { this.tileCache.clear(); this.markDirty(); }
}
