"""填充工具（Flood Fill）算法与区域笔划回归。"""
import unittest
from types import SimpleNamespace

from rwmap.document.gid import make_gid
from rwmap.document.layer import TileLayer
from rwmap.tools.fill_tool import FillTool


def make_layer(grid):
    h = len(grid)
    w = len(grid[0])
    cells = [grid[r][c] for r in range(h) for c in range(w)]
    return TileLayer(width=w, height=h, cells=cells)


class FillToolTest(unittest.TestCase):
    def setUp(self):
        self.tool = FillTool()

    def test_fill_whole_region(self):
        layer = make_layer([[1, 1], [1, 1]])
        out = self.tool.fill_region(SimpleNamespace(brush_gid=5), layer, 0, 0)
        self.assertEqual(len(out), 4)
        self.assertTrue(all(new == 5 for _, _, new in out))

    def test_fill_connected_only(self):
        # 1 1 2 / 1 2 2 ：左上角 1 的连通区只有 3 格。
        layer = make_layer([[1, 1, 2], [1, 2, 2]])
        out = self.tool.fill_region(SimpleNamespace(brush_gid=9), layer, 0, 0)
        coords = {(c, r) for c, r, _ in out}
        self.assertEqual(coords, {(0, 0), (1, 0), (0, 1)})
        self.assertTrue(all(new == 9 for _, _, new in out))

    def test_same_color_is_noop(self):
        layer = make_layer([[3, 3], [3, 3]])
        self.assertIsNone(
            self.tool.fill_region(SimpleNamespace(brush_gid=3), layer, 0, 0))

    def test_out_of_bounds(self):
        layer = make_layer([[1]])
        self.assertIsNone(
            self.tool.fill_region(SimpleNamespace(brush_gid=5), layer, 5, 5))

    def test_blocked_by_other(self):
        # 中心 2 阻断，外围 8 个 1 仍四连通成环。
        layer = make_layer([[1, 1, 1], [1, 2, 1], [1, 1, 1]])
        out = self.tool.fill_region(SimpleNamespace(brush_gid=7), layer, 0, 0)
        coords = {(c, r) for c, r, _ in out}
        self.assertEqual(len(coords), 8)
        self.assertNotIn((1, 1), coords)

    def test_desired_gid_none(self):
        # 填充不走单格写入，desired_gid 必须返回 None。
        layer = make_layer([[1]])
        self.assertIsNone(
            self.tool.desired_gid(SimpleNamespace(brush_gid=5), layer, 0, 0))

    def test_match_key_normalizes_before_compare(self):
        # 自动映射场景：set 层里 126(首格) 与 190(同图集非首格) 都算 Grass 标记，
        # 归一化后应连成一片；输出的 new_gid 仍是原始笔刷值。
        layer = make_layer([[1, 190, 1], [1, 126, 1], [1, 190, 1]])
        key = lambda raw: 126 if int(raw) in (126, 190) else int(raw)
        out = self.tool.fill_region(
            SimpleNamespace(brush_gid=9), layer, 1, 0, match_key=key)
        self.assertEqual({(c, r) for c, r, _ in out},
                         {(1, 0), (1, 1), (1, 2)})
        self.assertTrue(all(new == 9 for _, _, new in out))

    def test_match_key_preserves_flip_bits(self):
        # normalize_marker_gid 会保留翻转位，所以翻转格不应和未翻转格混填。
        plain, flipped = 126, make_gid(126, h=True)
        layer = make_layer([[flipped, plain]])
        key = lambda raw: raw
        out = self.tool.fill_region(
            SimpleNamespace(brush_gid=plain), layer, 0, 0, match_key=key)
        self.assertEqual({(c, r) for c, r, _ in out}, {(0, 0)})

    def test_mask_limits_region(self):
        layer = make_layer([[1] * 4 for _ in range(4)])
        out = self.tool.fill_region(
            SimpleNamespace(brush_gid=9), layer, 1, 1, mask=(1, 1, 2, 2))
        self.assertEqual({(c, r) for c, r, _ in out},
                         {(1, 1), (2, 1), (1, 2), (2, 2)})

    def test_mask_rejects_start_outside(self):
        layer = make_layer([[1] * 4 for _ in range(4)])
        self.assertIsNone(self.tool.fill_region(
            SimpleNamespace(brush_gid=9), layer, 0, 0, mask=(2, 2, 3, 3)))

    def test_max_cells_early_exit(self):
        layer = make_layer([[1] * 8 for _ in range(8)])
        self.assertIsNone(self.tool.fill_region(
            SimpleNamespace(brush_gid=9), layer, 0, 0, max_cells=10))


if __name__ == "__main__":
    unittest.main()
