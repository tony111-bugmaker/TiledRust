// 绘制时自动地图（手机版轻量版）
// 桌面版依赖游戏目录下的官方 rules.txt + 规则图；手机端离线使用，
// 改为从当前地图自身学习 set 层 3×3 图案 → Ground / Items 输出，
// 绘制 set 标记后对 affected 邻域做同样的局部重算。
import { GID_MASK } from './gid.js';

function norm(gid) { return (gid >>> 0) & GID_MASK; }

export function findLayer(doc, name) {
  return doc.layers.find(l => l.name.toLowerCase() === name.toLowerCase()) || null;
}

function patternKey(layer, col, row) {
  const vals = [];
  for (let dr = -1; dr <= 1; dr++) {
    for (let dc = -1; dc <= 1; dc++) {
      const c = col + dc, r = row + dr;
      vals.push(layer.inBounds(c, r) ? norm(layer.get(c, r)) : 0);
    }
  }
  return vals.join(',');
}

/** 从现有地图学习过渡规则。返回 { set, rules: Map<pattern, Map<层名, gid>>, outputs } */
export function learnRules(doc) {
  const set = findLayer(doc, 'set');
  const model = { set, rules: new Map(), outputs: [] };
  if (!set || set.kind !== 'tile') return model;
  model.outputs = doc.layers.filter(l => /^(ground|items)$/i.test(l.name) && l.kind === 'tile');
  if (!model.outputs.length) return model;

  // 先统计每个图案下每个输出层出现最多的 gid
  const counts = new Map();
  for (let r = 0; r < doc.height; r++) {
    for (let c = 0; c < doc.width; c++) {
      const key = patternKey(set, c, r);
      let perLayer = counts.get(key);
      if (!perLayer) { perLayer = new Map(); counts.set(key, perLayer); }
      for (const layer of model.outputs) {
        const gid = norm(layer.get(c, r));
        if (!gid) continue;
        let counter = perLayer.get(layer.name);
        if (!counter) { counter = new Map(); perLayer.set(layer.name, counter); }
        counter.set(gid, (counter.get(gid) || 0) + 1);
      }
    }
  }
  for (const [key, perLayer] of counts) {
    const resolved = new Map();
    for (const [name, counter] of perLayer) {
      let best = 0, bestN = 0;
      for (const [gid, n] of counter) if (n > bestN) { best = gid; bestN = n; }
      if (best) resolved.set(name, best);
    }
    if (resolved.size) model.rules.set(key, resolved);
  }
  return model;
}

/**
 * 对若干 set 格重算邻域过渡。
 * 返回 Map<层名, Array<[index, oldGid, newGid]>>，调用方负责写入与撤销。
 */
export function computeAutomap(doc, model, cells) {
  const result = new Map();
  if (!model || !model.set || !model.rules.size || !model.outputs.length) return result;
  const touched = new Set();
  for (const cell of cells) {
    for (let dr = -2; dr <= 2; dr++) {
      for (let dc = -2; dc <= 2; dc++) {
        const c = cell.col + dc, r = cell.row + dr;
        if (c >= 0 && r >= 0 && c < doc.width && r < doc.height) touched.add(r * doc.width + c);
      }
    }
  }
  for (const idx of touched) {
    const c = idx % doc.width, r = Math.floor(idx / doc.width);
    const entry = model.rules.get(patternKey(model.set, c, r));
    if (!entry) continue;
    for (const layer of model.outputs) {
      const want = entry.get(layer.name);
      if (!want) continue;
      const old = layer.get(c, r);
      if (norm(old) === want) continue;
      if (!result.has(layer.name)) result.set(layer.name, []);
      result.get(layer.name).push([layer.index(c, r), old, want]);
    }
  }
  return result;
}

/** 把任意基础地形 GID 归一到所属图集首格（规则只认首格标记） */
export function normalizeMarker(doc, rawGid) {
  const gid = norm(rawGid);
  if (!gid) return 0;
  for (const ts of doc.tilesets) {
    if (gid >= ts.firstGid && gid < ts.firstGid + (ts.count || 1)) return ts.firstGid;
  }
  return gid;
}
