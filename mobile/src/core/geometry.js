// 相机与几何工具（对齐桌面 utils/geometry.py Camera）

export class Camera {
  constructor(scale = 1, offsetX = 0, offsetY = 0, tileW = 20, tileH = 20) {
    this.scale = scale;
    this.offsetX = offsetX;
    this.offsetY = offsetY;
    this.tileW = tileW;
    this.tileH = tileH;
  }

  // 世界像素 → 屏幕像素
  toScreen(wx, wy) {
    return { x: wx * this.scale + this.offsetX, y: wy * this.scale + this.offsetY };
  }

  // 屏幕像素 → 世界像素
  toWorld(sx, sy) {
    return { x: (sx - this.offsetX) / this.scale, y: (sy - this.offsetY) / this.scale };
  }

  // 格坐标 → 屏幕像素（格子左上角）
  cellToScreen(col, row) {
    return this.toScreen(col * this.tileW, row * this.tileH);
  }

  // 屏幕像素 → 格坐标（向下取整）
  screenToCell(sx, sy) {
    const p = this.toWorld(sx, sy);
    return { col: Math.floor(p.x / this.tileW), row: Math.floor(p.y / this.tileH) };
  }

  clampScale(scale, min = 0.02, max = 4) {
    return Math.min(max, Math.max(min, scale));
  }

  // 以屏幕锚点为中心缩放，保持锚点下的世界坐标不动
  zoomAt(sx, sy, factor, min = 0.02, max = 4) {
    const before = this.toWorld(sx, sy);
    const next = this.clampScale(this.scale * factor, min, max);
    this.scale = next;
    const after = this.toWorld(sx, sy);
    this.offsetX += (after.x - before.x) * next;
    this.offsetY += (after.y - before.y) * next;
    return this;
  }

  // 平移（屏幕像素增量）
  pan(dx, dy) {
    this.offsetX += dx;
    this.offsetY += dy;
    return this;
  }

  // 让指定世界矩形适配视口，留 pad 像素边距
  fit(rect, vw, vh, pad = 24) {
    if (!rect || rect.w <= 0 || rect.h <= 0) return;
    const sx = (vw - pad * 2) / rect.w;
    const sy = (vh - pad * 2) / rect.h;
    this.scale = this.clampScale(Math.min(sx, sy));
    this.offsetX = (vw - rect.w * this.scale) / 2 - rect.x * this.scale;
    this.offsetY = (vh - rect.h * this.scale) / 2 - rect.y * this.scale;
  }
}

export function pointInRect(px, py, r, tol = 0) {
  return px >= r.x - tol && px <= r.x + r.w + tol && py >= r.y - tol && py <= r.y + r.h + tol;
}

export function clamp(v, lo, hi) { return Math.min(hi, Math.max(lo, v)); }

export function rectFromWorld(camera, rect) {
  const a = camera.toScreen(rect.x, rect.y);
  return { x: a.x, y: a.y, w: rect.w * camera.scale, h: rect.h * camera.scale };
}
