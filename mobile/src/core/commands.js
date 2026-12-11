// 撤销栈：对齐 QUndoStack 的 push→立即 redo 语义
export class Command {
  constructor(text = '') { this.text = text; }
  redo() {}
  undo() {}
  id() { return -1; }
  mergeWith(_other) { return false; }
}

export class DrawCommand extends Command {
  constructor(doc, layer, changes, opts = {}) {
    super(opts.text || '绘制图块');
    this.doc = doc; this.layer = layer;
    this.changes = changes.map(([idx, oldV, newV]) => [idx, oldV >>> 0, newV >>> 0]);
    this.mergeId = opts.mergeId ?? null;
    // skipFirstRedo：调用方已经手动改过 cells，push 时第一次 redo 不重复应用
    this.skipFirstRedo = !!opts.skipFirstRedo;
    this.refresh = opts.refresh || null;
  }
  id() { return this.mergeId == null ? -1 : 1000 + this.mergeId; }
  mergeWith(other) {
    if (this.mergeId == null || other.mergeId !== this.mergeId) return false;
    const known = new Map(this.changes.map(c => [c[0], c]));
    for (const c of other.changes) {
      if (known.has(c[0])) known.get(c[0])[2] = c[2];
      else this.changes.push([...c]);
    }
    return true;
  }
  redo() {
    for (const [idx, , nv] of this.changes) this.layer.cells[idx] = nv;
    this.layer.dirty = true; this.doc.dirty = true;
    this.refresh?.(this.layer);
  }
  undo() {
    for (const [idx, ov] of this.changes) this.layer.cells[idx] = ov;
    this.layer.dirty = true; this.doc.dirty = true;
    this.refresh?.(this.layer);
  }
  merge(other) { return this.mergeWith(other); }
}

export class BatchCommand extends Command {
  constructor(children = [], text = '批量编辑') { super(text); this.children = children; }
  add(cmd) { this.children.push(cmd); return this; }
  redo() { for (const c of this.children) c.redo(); }
  undo() { for (let i = this.children.length - 1; i >= 0; i--) this.children[i].undo(); }
}

export class ObjectCommand extends Command {
  constructor(layer, before, after, text = '编辑对象', refresh = null) {
    super(text); this.layer = layer;
    this.before = before; this.after = after;
    this.refresh = refresh;
  }
  _set(list) { this.layer.objects = list.map(o => o?.clone ? o.clone() : { ...o }); this.layer.dirty = true; this.refresh?.(this.layer); }
  redo() { this._set(this.after); }
  undo() { this._set(this.before); }
}

export function snapshot(layer) { return layer.objects.map(o => o.clone()); }

export class UndoStack {
  constructor(limit = 100) { this.undoStack = []; this.redoStack = []; this.limit = limit; this._cleanIndex = 0; }
  push(cmd) {
    if (cmd.skipFirstRedo) cmd.skipFirstRedo = false; // 首次跳过由构造方保证，后续 redo 必须应用
    else cmd.redo();
    const last = this.undoStack[this.undoStack.length - 1];
    if (last && last.id() !== -1 && last.id() === cmd.id() && last.mergeWith?.(cmd)) {
      this.redoStack.length = 0;
      return;
    }
    this.undoStack.push(cmd);
    if (this.undoStack.length > this.limit) this.undoStack.shift();
    this.redoStack.length = 0;
  }
  undo() {
    const c = this.undoStack.pop();
    if (!c) return null;
    c.undo(); this.redoStack.push(c); return c;
  }
  redo() {
    const c = this.redoStack.pop();
    if (!c) return null;
    c.redo(); this.undoStack.push(c); return c;
  }
  clear() { this.undoStack.length = 0; this.redoStack.length = 0; }
  get canUndo() { return this.undoStack.length > 0; }
  get canRedo() { return this.redoStack.length > 0; }
  get index() { return this.undoStack.length; }
}
