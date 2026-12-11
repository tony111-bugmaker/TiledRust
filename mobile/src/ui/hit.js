// 命中测试：绘制与点击读同一套当前矩形，反向遍历（后画的在上）
import { pointInRect } from '../core/geometry.js';
import { TOUCH } from './theme.js';

export function hitControl(layout, px, py, tolDp = TOUCH.hitTol) {
  const tol = tolDp * layout.dpr;
  const all = layout.all();
  for (let i = all.length - 1; i >= 0; i--) {
    const c = all[i];
    const r = layout.rect(c.id);
    if (r && pointInRect(px, py, r, tol)) return c;
  }
  return null;
}

export function hitObject(objects, worldX, worldY, tileW, tileH) {
  for (let i = objects.length - 1; i >= 0; i--) {
    const o = objects[i];
    const b = o.bounds(tileW, tileH);
    if (worldX >= b.x && worldX <= b.x + b.w && worldY >= b.y && worldY <= b.y + b.h) return o;
  }
  return null;
}

export function objectsInRect(objects, rect, tileW, tileH) {
  return objects.filter(o => {
    const b = o.bounds(tileW, tileH);
    return !(b.x + b.w < rect.x || b.x > rect.x + rect.w || b.y + b.h < rect.y || b.y > rect.y + rect.h);
  });
}

export function cellsInRect(rect, tileW, tileH) {
  const c0 = Math.max(0, Math.floor(rect.x / tileW));
  const r0 = Math.max(0, Math.floor(rect.y / tileH));
  const c1 = Math.floor((rect.x + rect.w) / tileW);
  const r1 = Math.floor((rect.y + rect.h) / tileH);
  const out = [];
  for (let r = r0; r <= r1; r++) for (let c = c0; c <= c1; c++) out.push([c, r]);
  return out;
}
