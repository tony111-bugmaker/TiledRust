"""纯数据的有向图自动布局（Sugiyama 分层框架的轻量实现）。

只依赖标准库，供触发器节点图调用。流程参考 Graphviz dot / dagre / ELK
共用的四阶段：断环 → 分层 → 重心法减少交叉 → 坐标分配。这里不插伪节点
（节点图用贝塞尔曲线画长边，不需要折线拐点），但会按长边邻居参与交叉排序。

布局方向是**从左到右**：层号决定 x，层内顺序决定 y。
"""
from __future__ import annotations

import heapq
from collections import deque
from dataclasses import dataclass, field


@dataclass
class LayoutResult:
    positions: dict[str, tuple[float, float]] = field(default_factory=dict)
    layers: list[list[str]] = field(default_factory=list)
    crossings_before: int = 0
    crossings_after: int = 0
    reversed_edges: list[tuple[str, str]] = field(default_factory=list)


def _edges_of(keys, edges):
    known = set(keys)
    return sorted({(u, v) for u, v in edges
                   if u in known and v in known and u != v})


def _break_cycles(nodes, edges):
    """BFS 分层 + 回边翻转，得到一个 DAG（最小反馈边集是 NP 难，取实用近似）。

    用 BFS 替代递归 DFS：长链地图（实测 1000 节点一条链）会撞 Python 默认
    递归上限，打开节点图时抛 RecursionError → 面板空白 / 界面像未响应。BFS
    用队列天然无深度限制，且产出的层级可直接喂给后面的分层布局。

    断环规则（保证结果无环）：
    * 从根出发 BFS 给每个节点分配层级 depth；
    * 边从深层指向浅层 → 翻转（回边）；
    * 同层之间的边按 key 字典序统一方向（小 → 大），避免同层成环；
    * 其余（浅 → 深）保留。
    """
    adj = {k: [] for k in nodes}
    for u, v in edges:
        adj[u].append(v)
    for outgoing in adj.values():
        outgoing.sort()

    depth: dict[str, int] = {}
    for root in nodes:
        if root in depth:
            continue
        depth[root] = 0
        queue = deque([root])
        while queue:
            u = queue.popleft()
            nd = depth[u] + 1
            for v in adj[u]:
                if v not in depth:
                    depth[v] = nd
                    queue.append(v)

    reversed_set: set[tuple[str, str]] = set()
    for u, v in edges:
        du, dv = depth[u], depth[v]
        if dv < du or (dv == du and u > v):
            reversed_set.add((u, v))
    directed = [(v, u) if e in reversed_set else e for e in edges]
    return directed, sorted(reversed_set)


def _assign_layers(nodes, edges):
    succ = {k: [] for k in nodes}
    pred = {k: [] for k in nodes}
    for u, v in edges:
        succ[u].append(v)
        pred[v].append(u)
    for neighbours in list(succ.values()) + list(pred.values()):
        neighbours.sort()

    indeg = {k: len(pred[k]) for k in nodes}
    # 堆替代 pop(0)+sort：后者每轮都整体搬移+排序，长链大图是 O(V²)。
    ready = [k for k in nodes if indeg[k] == 0]
    heapq.heapify(ready)
    rank = {k: 0 for k in nodes}
    done = 0
    while ready:
        u = heapq.heappop(ready)
        done += 1
        for v in succ[u]:
            rank[v] = max(rank[v], rank[u] + 1)
            indeg[v] -= 1
            if indeg[v] == 0:
                heapq.heappush(ready, v)
    if done != len(nodes):       # 防御：断环后理论上不该有环残留
        tail = max(rank.values(), default=0) + 1
        for k in nodes:
            if indeg[k] > 0:
                rank[k] = tail

    # 简单收紧：把离群节点尽量贴近邻居，减少长边（network simplex 的轻量替代）。
    for _ in range(3):
        changed = False
        for u in nodes:
            if succ[u]:
                new = min(rank[v] for v in succ[u]) - 1
                if pred[u]:
                    new = max(new, max(rank[p] for p in pred[u]) + 1)
                if new < rank[u]:
                    rank[u] = new
                    changed = True
        for v in nodes:
            if pred[v]:
                new = max(rank[u] for u in pred[v]) + 1
                if succ[v]:
                    new = min(new, min(rank[s] for s in succ[v]) - 1)
                if new > rank[v]:
                    rank[v] = new
                    changed = True
        if not changed:
            break

    layers = [[] for _ in range(max(rank.values(), default=0) + 1)]
    for k in nodes:
        layers[rank[k]].append(k)
    for layer in layers:
        layer.sort()
    return layers, pred, succ


def _crossings(layers, edges) -> int:
    order = {k: i for layer in layers for i, k in enumerate(layer)}
    rank = {k: i for i, layer in enumerate(layers) for k in layer}
    adjacent: dict[int, list[tuple[int, int]]] = {}
    for u, v in edges:
        if u in rank and v in rank and rank[v] == rank[u] + 1:
            adjacent.setdefault(rank[u], []).append((order[u], order[v]))
    total = 0
    for pairs in adjacent.values():
        if len(pairs) < 2:
            continue
        # 交叉数 = 按 a 排序后 b 序列的逆序对（a 相同不算交叉）。
        # 原来两两比较是 O(E²)，大图一层几百条边就卡住；用树状数组压到 O(E log E)。
        pairs.sort()
        max_b = max(b for _a, b in pairs)
        size = max_b + 2
        bit = [0] * (size + 1)
        inserted = 0
        i = 0
        while i < len(pairs):
            a = pairs[i][0]
            j = i
            while j < len(pairs) and pairs[j][0] == a:
                j += 1
            for k in range(i, j):
                idx = pairs[k][1] + 1
                le = 0
                while idx > 0:
                    le += bit[idx]
                    idx -= idx & -idx
                total += inserted - le
            for k in range(i, j):
                idx = pairs[k][1] + 1
                while idx <= size:
                    bit[idx] += 1
                    idx += idx & -idx
            inserted += j - i
            i = j
    return total


def _reduce_crossings(layers, edges, pred, succ):
    """上下扫几遍重心排序，再用相邻交换做局部收敛。"""
    best = [list(layer) for layer in layers]
    best_cross = _crossings(best, edges)
    current = [list(layer) for layer in layers]

    def sweep(down: bool):
        indices = range(1, len(current)) if down else range(len(current) - 2, -1, -1)
        for i in indices:
            fixed = current[i - 1] if down else current[i + 1]
            pos = {k: j for j, k in enumerate(fixed)}
            neighbours = pred if down else succ

            idx = {k: j for j, k in enumerate(current[i])}
            def key(k):
                vals = [pos[n] for n in neighbours[k] if n in pos]
                bary = sum(vals) / len(vals) if vals else float(idx[k])
                return (bary, idx[k], k)

            current[i] = sorted(current[i], key=key)

    for down in (True, False, True, False):
        sweep(down)
        count = _crossings(current, edges)
        if count < best_cross:
            best = [list(layer) for layer in current]
            best_cross = count

    # 相邻交换每次都要复制整张分层并全量重算交叉数：即使 _crossings 已优化到
    # O(E log E)，几百节点时也是 O(V) 次全量计算，秒级卡住。重心扫描四遍已经
    # 消掉大部分交叉，大图跳过这一步微调；小图保留原行为（测试基线在其上）。
    if sum(len(layer) for layer in best) <= 250:
        for _ in range(4):
            improved = False
            for i, layer in enumerate(best):
                for j in range(len(layer) - 1):
                    trial = [list(l) for l in best]
                    trial[i][j], trial[i][j + 1] = trial[i][j + 1], trial[i][j]
                    count = _crossings(trial, edges)
                    if count < best_cross:
                        best, best_cross, improved = trial, count, True
            if not improved:
                break
    return best, best_cross


def _enforce_gaps(values, gap: float) -> list[float]:
    out: list[float] = []
    prev = None
    for value in values:
        value = float(value)
        if prev is not None:
            value = max(value, prev + gap)
        out.append(value)
        prev = value
    return out


def _assign_vertical(layers, pred, succ, gap: float) -> dict[str, float]:
    """按邻居中位数对齐层内纵坐标，再保证同层不重叠。"""
    desired: dict[str, float] = {}
    for i, layer in enumerate(layers):
        values = []
        for k in layer:
            if i == 0:
                values.append(0.0)
                continue
            neighbours = [desired[p] for p in pred[k] if p in desired]
            values.append(sum(neighbours) / len(neighbours)
                          if neighbours else desired.get(k, 0.0))
        for k, y in zip(layer, _enforce_gaps(values, gap)):
            desired[k] = y
    # 向上对齐会把父层重新摊开，最后再向下扫一遍让子层重新居中。
    for i in range(len(layers) - 2, -1, -1):
        values = []
        for k in layers[i]:
            neighbours = [desired[s] for s in succ[k] if s in desired]
            values.append(sum(neighbours) / len(neighbours)
                          if neighbours else desired[k])
        for k, y in zip(layers[i], _enforce_gaps(values, gap)):
            desired[k] = y
    for i in range(1, len(layers)):
        values = []
        for k in layers[i]:
            neighbours = [desired[p] for p in pred[k] if p in desired]
            values.append(sum(neighbours) / len(neighbours)
                          if neighbours else desired[k])
        for k, y in zip(layers[i], _enforce_gaps(values, gap)):
            desired[k] = y
    return desired


def layered_positions(keys, edges, x0: float = 0.0, y0: float = 0.0,
                      node_w: float = 218.0, node_h: float = 92.0,
                      max_rows: int = 15) -> LayoutResult:
    """计算 ``keys`` 的分层布局坐标，返回位置与诊断信息。

    ``edges`` 是 ``(src, dst)`` 可迭代对象；端点不在 keys 里的边忽略。
    超宽层按 ``max_rows`` 折成多个子列，避免一张图被拉得过高。
    """
    nodes = sorted(set(keys))
    result = LayoutResult()
    if not nodes:
        return result

    unique = _edges_of(nodes, edges)
    directed, reversed_edges = _break_cycles(nodes, unique)
    layers, pred, succ = _assign_layers(nodes, directed)
    result.crossings_before = _crossings(layers, directed)
    layers, result.crossings_after = _reduce_crossings(layers, directed, pred, succ)
    result.layers = [list(layer) for layer in layers]
    result.reversed_edges = reversed_edges

    gap = node_h + 30.0
    column_gap = node_w + 48.0
    desired = _assign_vertical(layers, pred, succ, gap)
    max_rows = max(1, int(max_rows))

    x_cursor = x0
    for layer in layers:
        chunks = [layer[i:i + max_rows] for i in range(0, len(layer), max_rows)]
        if not chunks:                       # 空层也要留出列距
            x_cursor += column_gap + 90.0
            continue
        for ci, chunk in enumerate(chunks):
            # 单列时保留跨层对齐值；超宽层折成多列后每列单独压紧，
            # 否则第二列会从第一列末尾的高度开始，整张图被拉成楼梯。
            base = 0.0 if len(chunks) == 1 else min(desired[k] for k in chunk)
            ys = _enforce_gaps([desired[k] - base for k in chunk], gap)
            for k, y in zip(chunk, ys):
                result.positions[k] = (x_cursor + ci * column_gap, y0 + y)
        x_cursor += len(chunks) * column_gap + 90.0

    min_y = min(y for _x, y in result.positions.values())
    if min_y != y0:
        result.positions = {
            k: (x, y - min_y + y0) for k, (x, y) in result.positions.items()
        }
    return result
