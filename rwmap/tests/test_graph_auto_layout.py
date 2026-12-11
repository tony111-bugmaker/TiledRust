"""节点图自动布局：Sugiyama 分层 / 减交叉 / 对齐的纯数据回归。"""
from __future__ import annotations

import unittest

from rwmap.widgets.graph_layout import layered_positions


class LayeredLayoutTest(unittest.TestCase):
    def test_chain_flows_left_to_right_on_one_row(self):
        result = layered_positions(["a", "b", "c"], [("a", "b"), ("b", "c")])
        self.assertEqual(result.layers, [["a"], ["b"], ["c"]])
        xs = [result.positions[k][0] for k in ("a", "b", "c")]
        self.assertEqual(xs, sorted(xs))
        self.assertEqual(len(set(round(y, 3) for _x, y in result.positions.values())), 1)
        self.assertEqual(result.crossings_after, 0)

    def test_barycenter_swaps_order_to_remove_crossing(self):
        keys = ["a", "b", "c", "d"]
        edges = [("a", "d"), ("b", "c")]
        result = layered_positions(keys, edges)
        self.assertGreater(result.crossings_before, 0)
        self.assertEqual(result.crossings_after, 0)
        self.assertEqual(result.layers, [["a", "b"], ["d", "c"]])
        self.assertLess(result.positions["d"][1], result.positions["c"][1])

    def test_cycle_is_broken_without_hanging(self):
        result = layered_positions(
            ["a", "b", "c"], [("a", "b"), ("b", "c"), ("c", "a")])
        self.assertEqual(len(result.positions), 3)
        self.assertTrue(result.reversed_edges)
        self.assertEqual(len({tuple(round(v, 3) for v in p)
                              for p in result.positions.values()}), 3)

    def test_child_is_centered_between_its_parents(self):
        result = layered_positions(
            ["a", "b", "c", "d"],
            [("a", "d"), ("b", "d"), ("d", "c")])
        pos = result.positions
        mid = (pos["a"][1] + pos["b"][1]) / 2
        self.assertAlmostEqual(pos["d"][1], mid, places=3)
        self.assertAlmostEqual(pos["c"][1], mid, places=3)

    def test_disconnected_nodes_are_kept(self):
        result = layered_positions(["x", "a", "b"], [("a", "b")])
        self.assertEqual(set(result.positions), {"x", "a", "b"})
        self.assertIn("x", result.layers[0])

    def test_wide_layer_wraps_into_subcolumns_without_overlap(self):
        keys = [f"n{i:02d}" for i in range(30)]
        result = layered_positions(keys, [], max_rows=15)
        self.assertEqual(len(result.positions), 30)
        xs = sorted({round(x, 3) for x, _y in result.positions.values()})
        self.assertEqual(len(xs), 2)
        for column in xs:
            ys = sorted(y for x, y in result.positions.values()
                        if round(x, 3) == column)
            self.assertEqual(len(ys), 15)
            self.assertTrue(all(b - a >= 100 for a, b in zip(ys, ys[1:])))

    def test_origin_and_empty_input(self):
        result = layered_positions(["a", "b"], [("a", "b")], x0=100.0, y0=50.0)
        self.assertEqual(result.positions["a"], (100.0, 50.0))
        self.assertIsNone(layered_positions([], []).positions.get("a"))

    def test_long_chain_does_not_hit_recursion_limit(self):
        """尸潮类多对象图的长引用链：递归 DFS 会 RecursionError 让节点图打不开。"""
        n = 1500                       # > Python 默认递归上限 1000
        keys = [f"n{i:04d}" for i in range(n)]
        edges = list(zip(keys, keys[1:])) + [(keys[-1], keys[0])]  # 闭环 + 长链
        result = layered_positions(keys, edges, max_rows=15)
        self.assertEqual(len(result.positions), n)
        self.assertTrue(result.reversed_edges)
        # 断环后必须仍是 DAG：按层号前进，不能出现回边
        layer_of = {k: i for i, layer in enumerate(result.layers) for k in layer}
        for u, v in edges:
            if (v, u) in result.reversed_edges or (u, v) in result.reversed_edges:
                continue
            self.assertLessEqual(layer_of[u], layer_of[v], f"残留回边 {u}->{v}")

    def test_bfs_large_graph_finishes(self):
        """大图布局不能退化到秒级（相邻交换微调对 >250 节点跳过）。"""
        import time
        n = 3000
        keys = [f"n{i:04d}" for i in range(n)]
        edges = [(keys[i], keys[(i * 7 + 1) % n]) for i in range(n)]
        t = time.perf_counter()
        result = layered_positions(keys, edges, max_rows=15)
        self.assertLess(time.perf_counter() - t, 5.0)
        self.assertEqual(len(result.positions), n)


if __name__ == "__main__":
    unittest.main()
