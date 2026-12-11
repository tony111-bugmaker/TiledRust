// 触摸版节点图：DOM 节点 + SVG 贝塞尔边 + Pointer Events 手势
import {
  TYPE_DEFS, TRIGGER_TYPES, COMMON_PROPS, PROP_DEFS, TYPE_COLORS, EDGE_COLORS, EDGE_LABELS,
  LINK_PROPS, typeLabel, propLabel, typeProps, summaryKeysFor, escapeHtml, nodeColor,
} from './state.js';
import { graphFromDoc, docFromGraph } from './tmx_bridge.js';

const NODE_W = 176, NODE_H_BASE = 54, ROW_H = 20;

function nodeHeight(n) {
  const keys = summaryKeysFor(n.type).filter(k => k !== 'id' && !LINK_PROPS.includes(k) && n.props[k] !== undefined && n.props[k] !== '').slice(0, 4);
  return NODE_H_BASE + (keys.length + 1) * ROW_H;
}

export class GraphView {
  constructor(host, appState, hooks) {
    this.host = host; this.app = appState; this.hooks = hooks;
    this.g = { nodes: {}, edges: [], seq: 1 };
    this.view = { tx: 30, ty: 30, scale: 0.9 };
    this.selected = null;
    this.opened = false;
    this.mode = null;      // pan | dragNode | link | marquee
    this.pointers = new Map();
    this.base = null;
    this.drag = null;
    this.linkFrom = null;
    this._buildDom();
  }

  _buildDom() {
    this.host.innerHTML = `
      <div id="gbar" style="position:absolute;left:0;right:0;top:0;height:44px;background:#202a33;border-bottom:1px solid #46515c;display:flex;align-items:center;gap:6px;padding:0 8px;z-index:10;">
        <button data-a="back" style="padding:7px 10px;background:#33465a;color:#eaf2fb;border:0;border-radius:6px;font-size:13px;">返回地图</button>
        <button data-a="add" style="padding:7px 10px;background:#33465a;color:#eaf2fb;border:0;border-radius:6px;font-size:13px;">+ 节点</button>
        <button data-a="layout" style="padding:7px 10px;background:#33465a;color:#eaf2fb;border:0;border-radius:6px;font-size:13px;">自动布局</button>
        <button data-a="fit" style="padding:7px 10px;background:#33465a;color:#eaf2fb;border:0;border-radius:6px;font-size:13px;">适应</button>
        <button data-a="save" style="padding:7px 10px;background:#2f7fd6;color:#fff;border:0;border-radius:6px;font-size:13px;">写回地图</button>
        <span id="gstat" style="margin-left:auto;color:#96a4b2;font:12px monospace;"></span>
      </div>
      <div id="gworld" style="position:absolute;left:0;right:0;top:44px;bottom:0;overflow:hidden;touch-action:none;">
        <div id="gnodes" style="position:absolute;left:0;top:0;transform-origin:0 0;"></div>
        <svg id="gedges" style="position:absolute;left:0;top:0;overflow:visible;pointer-events:none;"></svg>
      </div>
      <div id="ginspector" style="position:absolute;right:0;top:44px;bottom:0;width:min(290px,80vw);background:#1b242c;border-left:1px solid #46515c;overflow:auto;padding:12px;display:none;color:#e8eef4;font:13px/1.5 system-ui,sans-serif;"></div>`;

    this.world = this.host.querySelector('#gworld');
    this.nodesEl = this.host.querySelector('#gnodes');
    this.svg = this.host.querySelector('#gedges');
    this.inspector = this.host.querySelector('#ginspector');
    this.stat = this.host.querySelector('#gstat');
    this.bar = this.host.querySelector('#gbar');

    this.bar.addEventListener('click', e => {
      const a = e.target.dataset?.a;
      if (!a) return;
      if (a === 'back') this.close();
      else if (a === 'add') this.addNode();
      else if (a === 'layout') this.autoLayout();
      else if (a === 'fit') this.fit();
      else if (a === 'save') this.saveToMap();
    });

    this.world.addEventListener('pointerdown', e => this.onDown(e));
    this.world.addEventListener('pointermove', e => this.onMove(e));
    this.world.addEventListener('pointerup', e => this.onUp(e));
    this.world.addEventListener('pointercancel', e => this.onUp(e));
    this.world.addEventListener('contextmenu', e => e.preventDefault());
  }

  open(appState) {
    this.app = appState;
    if (!this.app.doc) { this.hooks.toast('先打开一张地图'); return; }
    const g = graphFromDoc(this.app.doc);
    this.g = g;
    this.selected = null;
    this.opened = true;
    this.host.style.display = 'block';
    document.getElementById('app').style.display = 'none';
    this.fit();
    this.render();
    this.hooks.toast(`节点图：${Object.keys(this.g.nodes).length} 节点`);
  }
  close() {
    this.opened = false;
    this.host.style.display = 'none';
    document.getElementById('app').style.display = 'block';
    this.hooks.onDirty?.();
  }

  resize() { if (this.opened) { this.fit(); this.render(); } }

  screenToWorld(cx, cy) {
    const r = this.world.getBoundingClientRect();
    return { x: (cx - r.left - this.view.tx) / this.view.scale, y: (cy - r.top - this.view.ty) / this.view.scale };
  }

  applyView() {
    this.nodesEl.style.transform = `translate(${this.view.tx}px,${this.view.ty}px) scale(${this.view.scale})`;
    this.svg.style.transform = `translate(${this.view.tx}px,${this.view.ty}px) scale(${this.view.scale})`;
    // 不设巨大 width/height：SVG 用 1×1 viewport + overflow:visible，路径按世界坐标直接画
    this.svg.setAttribute('width', '1'); this.svg.setAttribute('height', '1');
  }
  fit() {
    const ns = Object.values(this.g.nodes);
    if (!ns.length) { this.view = { tx: 30, ty: 30, scale: 1 }; this.applyView(); return; }
    const w = this.world.clientWidth || 800, h = this.world.clientHeight || 600;
    const maxX = Math.max(...ns.map(n => n.x + NODE_W));
    const maxY = Math.max(...ns.map(n => n.y + nodeHeight(n)));
    const minX = Math.min(...ns.map(n => n.x)), minY = Math.min(...ns.map(n => n.y));
    const s = Math.min(1.2, Math.max(0.15, Math.min((w - 40) / Math.max(1, maxX - minX), (h - 40) / Math.max(1, maxY - minY))));
    this.view.scale = s;
    this.view.tx = (w - (maxX - minX) * s) / 2 - minX * s;
    this.view.ty = (h - (maxY - minY) * s) / 2 - minY * s;
    this.applyView();
  }

  render() {
    if (!this.opened) return;
    this.nodesEl.innerHTML = '';
    for (const n of Object.values(this.g.nodes)) {
      const el = document.createElement('div');
      el.className = 'gnode' + (this.selected === n.key ? ' sel' : '');
      el.dataset.key = n.key;
      el.style.cssText = `position:absolute;left:${n.x}px;top:${n.y}px;width:${NODE_W}px;`
        + `background:#26323c;border:1px solid ${this.selected === n.key ? '#8ec5ff' : '#46515c'};`
        + `border-radius:8px;color:#e8eef4;font:12px/1.4 system-ui,sans-serif;`
        + `box-shadow:0 2px 6px #0006;`; // 不要 overflow:hidden，否则边缘端口被裁成半圆
      const head = `<div style="background:${nodeColor(n)};color:#fff;padding:5px 8px;font-weight:500;display:flex;gap:6px;align-items:center;">
          <span style="background:#fff;border-radius:50%;width:8px;height:8px;flex:0 0 8px;"></span>
          <span style="flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(n.name || typeLabel(n.type))}</span>
          <span style="font-size:10px;opacity:.85;">#${escapeHtml(n.props.id || '')}</span></div>`;
      const keys = summaryKeysFor(n.type).filter(k => k !== 'id' && !LINK_PROPS.includes(k) && n.props[k] !== undefined && n.props[k] !== '').slice(0, 4);
      const rows = [`<div style="display:flex;padding:3px 8px;"><span style="color:#96a4b2;width:52px;">类型</span><span>${escapeHtml(typeLabel(n.type))}</span></div>`]
        .concat(keys.map(k => `<div style="display:flex;padding:3px 8px;"><span style="color:#96a4b2;width:52px;">${escapeHtml(propLabel(k))}</span><span style="flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">${escapeHtml(n.props[k])}</span></div>`))
        .join('');
      el.innerHTML = head + `<div style="padding:4px 0;">${rows}</div>`
        + `<div class="port out" data-out="${n.key}" title="输出" style="position:absolute;right:-9px;top:15px;width:18px;height:18px;border-radius:50%;background:#57c878;border:2px solid #101820;box-shadow:0 0 0 2px #26323c,0 1px 4px #0008;z-index:3;cursor:crosshair;touch-action:none;"></div>`
        + `<div class="port in" data-in="${n.key}" title="输入" style="position:absolute;left:-9px;top:15px;width:18px;height:18px;border-radius:50%;background:#8ec5ff;border:2px solid #101820;box-shadow:0 0 0 2px #26323c,0 1px 4px #0008;z-index:3;cursor:crosshair;touch-action:none;"></div>`;
      this.nodesEl.appendChild(el);
    }
    this.renderEdges();
    if (this.selected) this.renderInspector();
    this.stat.textContent = `${Object.keys(this.g.nodes).length} 节点 · ${this.g.edges.length} 连线 · ${Math.round(this.view.scale*100)}%`;
  }

  portPos(key, kind) {
    const n = this.g.nodes[key];
    if (!n) return null;
    // 端口 top=15px、直径 18px → 圆心 y = n.y + 24，与连线端点对齐
    return kind === 'out' ? { x: n.x + NODE_W, y: n.y + 24 } : { x: n.x, y: n.y + 24 };
  }
  renderEdges() {
    const defs = `<defs>${Object.entries(EDGE_COLORS).map(([t,c]) =>
      `<marker id="arw-${t}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 z" fill="${c}"/></marker>`).join('')}</defs>`;
    let body = '';
    for (const e of this.g.edges) {
      const a = this.portPos(e.from, 'out'), b = this.portPos(e.to, 'in');
      if (!a || !b) continue;
      const dx = Math.max(50, Math.abs(b.x - a.x) * 0.5);
      const col = EDGE_COLORS[e.type] || '#999';
      body += `<path d="M ${a.x} ${a.y} C ${a.x+dx} ${a.y}, ${b.x-dx} ${b.y}, ${b.x} ${b.y}" fill="none" stroke="${col}" stroke-width="2" marker-end="url(#arw-${e.type})" opacity=".9"/>`;
      body += `<text x="${(a.x+b.x)/2}" y="${(a.y+b.y)/2-6}" fill="${col}" font-size="11" text-anchor="middle">${EDGE_LABELS[e.type]||''}</text>`;
    }
    if (this.linkFrom) {
      const a = this.portPos(this.linkFrom, 'out');
      if (a && this.drag) body += `<path d="M ${a.x} ${a.y} L ${this.drag.x} ${this.drag.y}" fill="none" stroke="#e0a23c" stroke-width="2" stroke-dasharray="5,4"/>`;
    }
    this.svg.innerHTML = defs + body;
  }

  renderInspector() {
    const n = this.g.nodes[this.selected];
    if (!n) { this.inspector.style.display = 'none'; return; }
    this.inspector.style.display = 'block';
    const typeOpts = TRIGGER_TYPES.map(t => `<option value="${t}" ${t===n.type?'selected':''}>${typeLabel(t)}</option>`).join('');
    const keys = [...new Set([...summaryKeysFor(n.type), ...Object.keys(n.props)])];
    const rows = keys.map(k => `<div style="margin:8px 0;"><label style="display:block;color:#96a4b2;font-size:12px;">${escapeHtml(propLabel(k))}</label>
      <input data-prop="${escapeHtml(k)}" value="${escapeHtml(n.props[k]||'')}" style="width:100%;padding:7px;background:#151b21;color:#e8eef4;border:1px solid #46515c;border-radius:5px;font:13px system-ui;"></div>`).join('');
    this.inspector.innerHTML = `<h3 style="margin:0 0 10px;font-size:14px;font-weight:500;">节点属性</h3>
      <div>名称 <input data-prop="__name" value="${escapeHtml(n.name)}" style="width:100%;padding:7px;background:#151b21;color:#e8eef4;border:1px solid #46515c;border-radius:5px;"></div>
      <div style="margin:8px 0;">类型 <select id="gtype" style="width:100%;padding:7px;background:#151b21;color:#e8eef4;border:1px solid #46515c;border-radius:5px;">${typeOpts}</select></div>
      ${rows}
      <div style="display:flex;gap:6px;margin-top:14px;">
        <button id="gapply" style="flex:1;padding:9px;background:#2f7fd6;color:#fff;border:0;border-radius:6px;">应用</button>
        <button id="gdel" style="flex:1;padding:9px;background:#a04040;color:#fff;border:0;border-radius:6px;">删除</button>
      </div>
      <div style="margin-top:12px;color:#96a4b2;font-size:12px;">从右侧绿点拖到目标节点左侧蓝点可连线。三指缩放/平移，双指拖空白平移。</div>`;
    this.inspector.querySelector('#gapply').onclick = () => {
      n.name = this.inspector.querySelector('[data-prop="__name"]').value;
      n.type = this.inspector.querySelector('#gtype').value;
      for (const inp of this.inspector.querySelectorAll('[data-prop]:not([data-prop="__name"])')) {
        const k = inp.dataset.prop, v = inp.value;
        if (v) n.props[k] = v; else delete n.props[k];
      }
      if (n.props.id) delete n.props.id; // id 用 tmxId 管理
      this.render();
    };
    this.inspector.querySelector('#gdel').onclick = () => {
      delete this.g.nodes[this.selected];
      this.g.edges = this.g.edges.filter(e => e.from !== this.selected && e.to !== this.selected);
      this.selected = null; this.render();
    };
  }

  addNode() {
    let seq = this.g.seq++;
    const key = `n${seq}`;
    const n = { key, type: 'basic', name: '新节点', x: 80 + (seq % 5) * 220, y: 80 + Math.floor(seq / 5) * 140, props: {} };
    this.g.nodes[key] = n;
    this.selected = key;
    this.render();
  }

  autoLayout() {
    const ns = Object.values(this.g.nodes);
    const depth = new Map();
    const incoming = new Map(ns.map(n => [n.key, 0]));
    for (const e of this.g.edges) if (incoming.has(e.to)) incoming.set(e.to, incoming.get(e.to) + 1);
    let queue = ns.filter(n => incoming.get(n.key) === 0).map(n => n.key);
    let pass = 0;
    while (queue.length && pass++ < 100) {
      for (const k of queue) depth.set(k, depth.get(k) || 0);
      const next = [];
      for (const e of this.g.edges) {
        if (!queue.includes(e.from)) continue;
        const d = (depth.get(e.from) || 0) + 1;
        depth.set(e.to, Math.max(depth.get(e.to) || 0, d));
        next.push(e.to);
      }
      queue = [...new Set(next)].filter(k => !depth.has(k) || k);
      if (pass > 20) break;
    }
    const byDepth = new Map();
    for (const n of ns) {
      const d = depth.get(n.key) || 0;
      if (!byDepth.has(d)) byDepth.set(d, []);
      byDepth.get(d).push(n);
    }
    for (const [d, arr] of byDepth) arr.forEach((n, i) => { n.x = 60 + d * 240; n.y = 60 + i * 140; });
    this.fit(); this.render();
    this.hooks.toast('已自动布局');
  }

  saveToMap() {
    try {
      const r = docFromGraph(this.app.doc, this.g, this.app.undo, () => this.hooks.onDirty?.());
      this.hooks.toast(`已写回地图：${r.count} 个触发器对象`);
    } catch (e) { this.hooks.toast('写回失败：' + (e.message || e)); }
  }

  // ---------- Pointer 手势 ----------
  onDown(e) {
    e.preventDefault();
    this.world.setPointerCapture?.(e.pointerId);
    const p = { x: e.clientX, y: e.clientY };
    const target = e.target;
    const portOut = target.closest?.('.port.out');
    const nodeEl = target.closest?.('.gnode');

    if (portOut && this.pointers.size === 0) {
      this.mode = 'link'; this.linkFrom = portOut.dataset.out;
      const w = this.screenToWorld(p.x, p.y);
      this.drag = w; this.renderEdges();
      return;
    }
    this.pointers.set(e.pointerId, { ...p, startX: p.x, startY: p.y });
    if (this.pointers.size === 1) {
      if (nodeEl) {
        this.mode = 'dragNode';
        const key = nodeEl.dataset.key, n = this.g.nodes[key];
        const w = this.screenToWorld(p.x, p.y);
        this.drag = { key, dx: w.x - n.x, dy: w.y - n.y };
        this.selected = key; this.render();
      } else {
        this.mode = 'pan';
        this.base = { ...this.view, w: p.x, h: p.y };
      }
    } else if (this.pointers.size >= 2) {
      this.mode = 'zoomPan';
      this.base = this.snapshot([...this.pointers.values()]);
    }
  }

  onMove(e) {
    e.preventDefault();
    const p = { x: e.clientX, y: e.clientY };
    if (this.mode === 'link') {
      this.drag = this.screenToWorld(p.x, p.y); this.renderEdges(); return;
    }
    if (!this.pointers.has(e.pointerId)) return;
    const rec = this.pointers.get(e.pointerId);
    rec.x = p.x; rec.y = p.y;
    const pts = [...this.pointers.values()];
    if (this.mode === 'pan' && pts.length === 1) {
      this.view.tx = this.base.tx + (p.x - this.base.w);
      this.view.ty = this.base.ty + (p.y - this.base.h);
      this.applyView();
    } else if (this.mode === 'dragNode' && pts.length === 1 && this.drag) {
      const w = this.screenToWorld(p.x, p.y);
      const n = this.g.nodes[this.drag.key];
      if (n) { n.x = w.x - this.drag.dx; n.y = w.y - this.drag.dy; this.render(); }
    } else if (this.mode === 'zoomPan' && pts.length >= 2) {
      const cx = pts.reduce((s,q)=>s+q.x,0)/pts.length, cy = pts.reduce((s,q)=>s+q.y,0)/pts.length;
      const dist = Math.hypot(pts[0].x-pts[1].x, pts[0].y-pts[1].y);
      this.view.scale = Math.min(2.5, Math.max(0.15, this.base.scale * (dist / Math.max(1,this.base.dist))));
      this.view.tx = this.base.tx + (cx - this.base.cx);
      this.view.ty = this.base.ty + (cy - this.base.cy);
      this.applyView();
    }
  }

  onUp(e) {
    e.preventDefault();
    if (this.mode === 'link') {
      const target = document.elementFromPoint(e.clientX, e.clientY);
      const portIn = target?.closest?.('.port.in');
      if (portIn && this.linkFrom && portIn.dataset.in !== this.linkFrom) {
        const to = portIn.dataset.in;
        if (!this.g.edges.some(x => x.from === this.linkFrom && x.to === to && x.type === 'alsoActivate')) {
          this.g.edges.push({ from: this.linkFrom, to, type: 'alsoActivate' });
        }
      }
      this.linkFrom = null; this.drag = null; this.mode = null; this.renderEdges();
      return;
    }
    this.pointers.delete(e.pointerId);
    if (this.pointers.size === 0) { this.mode = null; this.base = null; }
  }

  snapshot(pts) {
    const cx = pts.reduce((s,p)=>s+p.x,0)/pts.length, cy = pts.reduce((s,p)=>s+p.y,0)/pts.length;
    const dist = pts.length >= 2 ? Math.hypot(pts[0].x-pts[1].x, pts[0].y-pts[1].y) : 1;
    return { cx, cy, dist, scale: this.view.scale, tx: this.view.tx, ty: this.view.ty };
  }
}
