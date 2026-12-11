// Pointer Events 手势状态机
// 选择工具：单指点选/拖动平移；双指框选；双指轻点=适应窗口；三指缩放/平移
// 其他工具：单指绘制；双指缩放/平移；三指左右滑预留撤销/重做
import { hitControl } from './hit.js';

export class Gestures {
  constructor(canvas, layout, state, handlers) {
    this.canvas = canvas; this.layout = layout; this.state = state; this.h = handlers;
    this.pointers = new Map(); // pointerId -> {x,y,startX,startY,onControl}
    this.mode = null;
    this.base = null;
    this.longPressTimer = null;
    this.longPressFired = false;
    this.moved = false;
    canvas.addEventListener('pointerdown', e => this.down(e));
    canvas.addEventListener('pointermove', e => this.move(e));
    canvas.addEventListener('pointerup', e => this.up(e));
    canvas.addEventListener('pointercancel', e => this.up(e));
    canvas.addEventListener('contextmenu', e => e.preventDefault());
  }

  pos(e) {
    const r = this.canvas.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  }

  down(e) {
    e.preventDefault();
    this.canvas.setPointerCapture?.(e.pointerId);
    const p = this.pos(e);
    const hit = hitControl(this.layout, p.x, p.y, 4);
    const onControl = !!hit;
    this.pointers.set(e.pointerId, { ...p, lastX: p.x, lastY: p.y, startX: p.x, startY: p.y, onControl, onControlId: hit?.id || null });
    this.moved = false;
    this.longPressFired = false;
    const n = this.pointers.size;
    this.clearLongPress();

    if (n === 1) {
      // 控件：直接记录，抬起时点击
      if (onControl) { this.mode = 'control'; return; }
      this.mode = this.state.tool === 'select' ? 'maybeSelect' : 'draw';
      if (this.mode === 'draw') this.h.drawStart?.(p);
      this.startLongPress(p);
    } else if (n === 2) {
      this.clearLongPress();
      if (this.mode === 'draw') this.h.drawEnd?.();
      const pts = [...this.pointers.values()];
      const isSelect = this.state.tool === 'select';
      this.mode = isSelect ? 'marquee' : 'zoomPan';
      this.base = this.snapshot(pts);
      if (isSelect) this.h.marqueeStart?.(this.base);
    } else if (n >= 3) {
      this.clearLongPress();
      if (this.mode === 'draw') this.h.drawEnd?.();
      if (this.mode === 'marquee') this.h.marqueeCancel?.();
      this.mode = 'zoomPan';
      this.base = this.snapshot([...this.pointers.values()].slice(0, 3));
    }
    this.h.probe?.();
  }

  move(e) {
    e.preventDefault();
    if (!this.pointers.has(e.pointerId)) return;
    const p = this.pos(e);
    const rec = this.pointers.get(e.pointerId);
    if (Math.hypot(p.x - rec.startX, p.y - rec.startY) > 8) { this.moved = true; this.clearLongPress(); }
    rec.x = p.x; rec.y = p.y;
    const pts = [...this.pointers.values()];

    if (this.mode === 'maybeSelect' && pts.length === 1 && this.moved) {
      this.mode = 'pan';
    }
    if (this.mode === 'pan' && pts.length === 1) {
      this.h.pan?.(p.x - (rec.lastX ?? p.x), p.y - (rec.lastY ?? p.y));
    }
    if (this.mode === 'draw' && pts.length === 1) this.h.drawMove?.(p);
    if (pts.length === 1 && !rec.onControl) this.h.hover?.(p);
    if (this.mode === 'marquee' && pts.length >= 2) this.h.marqueeMove?.(pts[0], pts[1]);
    if (this.mode === 'zoomPan' && pts.length >= 2) {
      const use = pts.length >= 3 ? pts.slice(0, 3) : pts;
      this.h.zoomPan?.(this.base, use);
    }
    for (const pt of pts) { pt.lastX = pt.x; pt.lastY = pt.y; }
    this.h.probe?.();
  }

  up(e) {
    e.preventDefault();
    this.clearLongPress();
    const rec = this.pointers.get(e.pointerId);
    if (!rec) return;
    const p = this.pos(e);
    const wasMode = this.mode;
    const wasCount = this.pointers.size;
    this.pointers.delete(e.pointerId);
    this.canvas.releasePointerCapture?.(e.pointerId);

    if (wasMode === 'control' && wasCount === 1 && !this.moved) {
      const c = hitControl(this.layout, p.x, p.y, 10);
      if (c && c.id === rec.onControlId) this.h.tapControl?.(c);
      else if (c) this.h.tapControl?.(c);
    } else if (wasMode === 'maybeSelect' && wasCount === 1 && !this.moved && !this.longPressFired) {
      this.h.tap?.(p);
    } else if (wasMode === 'marquee') {
      if (wasCount === 2 && !this.moved) this.h.fit?.();
      else this.h.marqueeEnd?.();
    } else if (wasMode === 'draw' && wasCount === 1) {
      this.h.drawEnd?.();
    }

    // 手指减少后重新进入稳定单指态
    if (this.pointers.size === 1) {
      const only = [...this.pointers.values()][0];
      only.lastX = only.x; only.lastY = only.y;
      this.mode = this.state.tool === 'select' ? 'pan' : 'draw';
    } else if (this.pointers.size === 0) {
      this.mode = null; this.base = null;
    }
    this.h.probe?.();
  }

  snapshot(pts) {
    const n = pts.length;
    const cx = pts.reduce((s, p) => s + p.x, 0) / n;
    const cy = pts.reduce((s, p) => s + p.y, 0) / n;
    const dist = n >= 2 ? Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) : 1;
    const scale = this.state.camera.scale;
    const offX = this.state.camera.offsetX, offY = this.state.camera.offsetY;
    return { cx, cy, dist, scale, offX, offY };
  }

  startLongPress(p) {
    this.longPressTimer = setTimeout(() => {
      if (this.pointers.size === 1 && !this.moved) {
        this.longPressFired = true;
        this.h.longPress?.(p);
      }
    }, 420);
  }
  clearLongPress() { if (this.longPressTimer) { clearTimeout(this.longPressTimer); this.longPressTimer = null; } }
}
