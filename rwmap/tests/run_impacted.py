"""按改动文件挑选相关回归用例，取代每次无差别跑全量 700+ 例。

用法（在项目根目录执行）：

    .venv\\Scripts\\python.exe -m rwmap.tests.run_impacted \\
        rwmap/widgets/transform_icons.py rwmap/widgets/object_toolbar.py

    .venv\\Scripts\\python.exe -m rwmap.tests.run_impacted --list <路径…>
    .venv\\Scripts\\python.exe -m rwmap.tests.run_impacted --all
    .venv\\Scripts\\python.exe -m rwmap.tests.run_impacted --all --jobs 8
    .venv\\Scripts\\python.exe -m rwmap.tests.run_impacted --all --timeout 60

``--all`` 默认并行跑（最多 8 个进程），因为 Qt 用例大多在每个用例里
新建主窗口，全量 90 个模块串行要约 9 分钟；``--jobs 1`` 可退回单进程。
超时会单独报告，并根据用例进度标记指出卡在哪一条测试，不与测试失败混淆。
``--failfast`` 让首个失败 / 超时立即终止其余模块，不必等整轮结束。

选测试的规则（只用标准库，不依赖 git / pytest）：

1. 改动的是测试文件 → 直接跑它。
2. 改动的是源码文件 → 取它导出的符号名 + 模块名，在测试源码里做全词匹配。
3. 再找「直接 import 了该文件」的源码模块，把它们导出的符号也纳入匹配，
   这样只改一个叶子模块（如 transform_icons.py）也不会漏掉工具栏测试。
4. ROUTES 是少数跨模块场景的人工补充（主窗口 / 主题 / 文档等）。
"""
from __future__ import annotations

import argparse
import ast
import concurrent.futures
import json
import os
import re
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path

from rwmap.tests._module_worker import BEGIN, END, MARKER

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[2]
TEST_DIR = ROOT / "rwmap" / "tests"
PKG = "rwmap.tests"

# 跨模块改动的人工路由：源码路径片段 → 测试模块名（不含 .py）。
ROUTES: dict[str, tuple[str, ...]] = {
    "app/main_window.py": (
        "test_map_menu_tiled", "test_view_menu_tiled", "test_gui_smoke",
        "test_multidoc", "test_ui_round9", "test_ui_round10",
    ),
    "theme.py": ("test_theme_two_color", "test_ui_round10", "test_gui_smoke"),
    "app/panel_layout.py": ("test_panel_settings", "test_ui_round10"),
    "document/": ("test_roundtrip", "test_tmx_writer_team",
                  "test_undo_coverage", "test_multidoc"),
    "io/": ("test_roundtrip", "test_tmx_writer_team", "test_layer_codec"),
    "rw/automapping.py": ("test_automapping", "test_automapping_live",
                          "test_pen_automapping"),
}


def _exports(path: Path) -> set[str]:
    """取模块顶层导出的公开名字（函数 / 类 / 赋值常量）。"""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return set()
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
    names.discard("annotations")
    return {n for n in names if not n.startswith("_")}


def _module_name(path: Path) -> str:
    return path.stem[5:] if path.stem.startswith("test_") else path.stem


def _source_files():
    return [p for p in (ROOT / "rwmap").rglob("*.py")
            if "tests" not in p.parts and "probe" not in p.parts]


def _importers(target: Path) -> set[Path]:
    """找直接 import 了 target 的源码模块（一层反向依赖）。"""
    tail = target.stem
    out: set[Path] = set()
    for src in _source_files():
        if src == target:
            continue
        try:
            text = src.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        if re.search(rf"\b{tail}\b", text) and (
                f"import {tail}" in text or f" {tail} import" in text
                or f".{tail}" in text):
            out.add(src)
    return out


def select(changed: list[Path]) -> dict[str, list[str]]:
    """返回 {测试模块名: [命中原因…]}。"""
    tests = sorted(TEST_DIR.glob("test_*.py"))
    texts = {}
    for t in tests:
        try:
            texts[t.stem] = t.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            texts[t.stem] = ""
    chosen: dict[str, list[str]] = {}

    def add(name: str, why: str):
        if name in texts:
            chosen.setdefault(name, []).append(why)

    for path in changed:
        label = path.name
        if path.name.startswith("test_") and path.parent == TEST_DIR:
            add(path.stem, f"测试文件本身变更: {label}")
            continue
        rel = path.resolve().relative_to(ROOT).as_posix() if path.is_absolute() \
            else path.as_posix()
        for frag, names in ROUTES.items():
            if frag in rel:
                for n in names:
                    add(n, f"人工路由: {frag}")
        if not path.exists():
            continue
        tokens = _exports(path) | {path.stem}
        for importer in _importers(path):
            tokens |= _exports(importer)
        # 高频通用名（MainWindow 之类）在大部分测试里都出现，不能用来选测试。
        limit = max(3, int(len(tests) * 0.35))
        useful = {
            tok for tok in tokens
            if len(tok) >= 4 and sum(
                bool(re.search(rf"\b{re.escape(tok)}\b", t))
                for t in texts.values()) <= limit
        }
        for test_name, text in texts.items():
            hit = [tok for tok in useful
                   if re.search(rf"\b{re.escape(tok)}\b", text)]
            if hit:
                add(test_name, f"{label} → {', '.join(sorted(hit)[:4])}")
    return chosen


MODULE_TIMEOUT = 180  # 单模块默认最长运行秒数，防某个 Qt 用例挂死拖住整轮


def _as_text(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", "replace")
    return str(value)


def _progress(text: str):
    """从 worker 的 BEGIN/END 标记还原进度，返回 (已启动, 已完成, 当前卡住的用例)。"""
    started = finished = 0
    open_tests: list[str] = []
    for line in text.splitlines():
        if line.startswith(BEGIN + "\t"):
            started += 1
            open_tests.append(line[len(BEGIN) + 1:])
        elif line.startswith(END + "\t"):
            tid = line[len(END) + 1:]
            finished += 1
            if open_tests and open_tests[-1] == tid:
                open_tests.pop()
    return started, finished, (open_tests[-1] if open_tests else None)


def _run_parallel(names: list[str], jobs: int, timeout: int = MODULE_TIMEOUT,
                  failfast: bool = False) -> dict[str, dict]:
    """按模块分进程跑，返回每个模块的结果字典。

    Qt 对象不宜跨模块复用，一个模块一个进程反而最稳；并行只负责缩短墙钟
    时间。子进程跑完直接 os._exit，绕开 PySide6 解释器收尾时的偶发 exit 127。
    结果按完成顺序即时打印；``failfast`` 时首个异常会终止其余 worker，
    不必等整轮跑完。
    """
    env = os.environ.copy()
    env["QT_QPA_PLATFORM"] = "offscreen"
    env["PYTHONPATH"] = os.pathsep.join(
        p for p in (str(ROOT), env.get("PYTHONPATH", "")) if p)
    lock = threading.Lock()
    procs: dict[str, subprocess.Popen] = {}

    def kill_all() -> int:
        with lock:
            victims = [p for p in procs.values() if p.poll() is None]
            for p in victims:
                p.kill()
        return len(victims)

    def run_one(name: str):
        t0 = time.perf_counter()
        module = f"{PKG}.{name}"
        try:
            proc = subprocess.Popen(
                [sys.executable, "-B", "-m", "rwmap.tests._module_worker", module],
                cwd=str(ROOT), env=env,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            )
        except OSError as exc:
            return name, {
                "name": name, "kind": "crash", "ok": False, "tests": 0,
                "failures": 0, "errors": 0, "skipped": 0,
                "details": [f"worker 启动失败: {exc}"],
                "wall": round(time.perf_counter() - t0, 2),
            }
        with lock:
            procs[name] = proc
        try:
            out, err = proc.communicate(timeout=timeout)
            returncode = proc.returncode
        except subprocess.TimeoutExpired:
            proc.kill()
            out, err = proc.communicate()
            out, err = _as_text(out), _as_text(err)
            started, finished, stuck = _progress(out)
            where = f"，卡在 {stuck}" if stuck else ""
            return name, {
                "name": name, "kind": "timeout", "ok": False,
                "timeout": timeout, "stuck_test": stuck,
                "tests": started, "failures": 0, "errors": 0, "skipped": 0,
                "progress": f"{finished}/{started}",
                "details": [f"模块运行超过 {timeout}s{where}；"
                            f"已完成 {finished}/{started} 例"],
                "wall": round(time.perf_counter() - t0, 2),
            }
        finally:
            with lock:
                procs.pop(name, None)

        payload = None
        for line in reversed((out or "").splitlines()):
            if line.startswith(MARKER):
                try:
                    payload = json.loads(line[len(MARKER):])
                    break
                except json.JSONDecodeError:
                    continue
        if payload is not None:
            payload["kind"] = "tests"
        else:
            # 没拿到结果 JSON：worker 自身崩了/导入失败，不是测试失败。
            started, finished, stuck = _progress(out or "")
            tail = (err or out or "worker 无输出").strip()[-800:]
            where = f"（卡在 {stuck}）" if stuck else ""
            payload = {
                "name": name, "kind": "crash", "ok": False,
                "returncode": returncode, "tests": started,
                "failures": 0, "errors": 0, "skipped": 0,
                "details": [f"worker 异常退出，returncode={returncode}{where}",
                            tail],
            }
        payload["wall"] = round(time.perf_counter() - t0, 2)
        return name, payload

    results: dict[str, dict] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=jobs) as pool:
        futures = {pool.submit(run_one, n): n for n in names}
        try:
            for future in concurrent.futures.as_completed(futures):
                name = futures[future]
                try:
                    name, payload = future.result()
                except Exception as exc:  # worker 线程自身的意外异常
                    payload = {
                        "name": name, "kind": "crash", "ok": False, "tests": 0,
                        "failures": 0, "errors": 0, "skipped": 0,
                        "details": [f"worker 线程异常: {exc}"],
                        "wall": 0.0,
                    }
                results[name] = payload
                kind = payload.get("kind", "tests")
                flag = "OK  " if payload["ok"] else {
                    "timeout": "TIME", "crash": "CRASH",
                }.get(kind, "FAIL")
                extra = ""
                if kind == "timeout" and payload.get("stuck_test"):
                    extra = f" ← {payload['stuck_test']}"
                print(f"  [{flag}] {name}: {payload['tests']} 例, "
                      f"{payload['wall']:.1f}s{extra}", flush=True)
                if failfast and not payload["ok"]:
                    killed = kill_all()
                    for f in futures:
                        f.cancel()
                    print(f"  [failfast] 已终止其余 {killed} 个正在运行的模块",
                          flush=True)
                    break
        finally:
            kill_all()
    return results


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="按改动文件跑相关回归测试")
    ap.add_argument("paths", nargs="*", help="改动过的源码 / 测试文件路径")
    ap.add_argument("--list", action="store_true", help="只列出将运行的测试")
    ap.add_argument("--all", action="store_true", help="跑全量（覆盖自动选择）")
    ap.add_argument("--jobs", type=int, default=None,
                    help="并行进程数；0=自动（最多8），默认全量8/定向1")
    ap.add_argument("--timeout", type=int, default=MODULE_TIMEOUT,
                    help=f"单模块超时秒数（默认 {MODULE_TIMEOUT}）")
    ap.add_argument("--failfast", action="store_true",
                    help="首个失败/超时后立即终止其余模块")
    args = ap.parse_args(argv)

    if args.jobs is None:
        jobs = min(8, os.cpu_count() or 1) if args.all else 1
    elif args.jobs == 0:
        jobs = min(8, os.cpu_count() or 1)
    else:
        jobs = max(1, args.jobs)

    sys.path.insert(0, str(ROOT))
    if args.all:
        names = sorted(t.stem for t in TEST_DIR.glob("test_*.py"))
        reasons = {n: ["--all"] for n in names}
    else:
        if not args.paths:
            ap.error("请给出改动文件路径，或用 --all 跑全量")
        changed = [(ROOT / p).resolve() if Path(p).is_absolute()
                   else (ROOT / p) for p in args.paths]
        reasons = select(changed)
        names = sorted(reasons)
    if not names:
        print("没有匹配的测试文件（请检查路径或用 ROUTES 补充路由）", file=sys.stderr)
        return 1

    print(f"选中 {len(names)} 个测试模块（并行度 {jobs}）：")
    for n in names:
        print(f"  - {n}: {'; '.join(reasons[n][:2])}")
    if args.list:
        return 0

    t0 = time.perf_counter()
    if jobs > 1 and len(names) > 1:
        results = _run_parallel(names, jobs, args.timeout, args.failfast)
        total = sum(r["tests"] for r in results.values())
        skipped = sum(r["skipped"] for r in results.values())
        bad = [r for r in results.values() if not r["ok"]]
        test_failed = [r for r in bad if r.get("kind", "tests") == "tests"]
        timed_out = [r for r in bad if r.get("kind") == "timeout"]
        crashed = [r for r in bad if r.get("kind") == "crash"]
        print(f"\n总计 {total} 例，跳过 {skipped}，"
              f"测试失败 {len(test_failed)}，超时 {len(timed_out)}，"
              f"worker 异常 {len(crashed)}，墙钟 {time.perf_counter() - t0:.1f}s")
        for title, group in (("测试失败模块", test_failed),
                             ("超时模块（非测试失败，可能挂死）", timed_out),
                             ("worker 异常模块", crashed)):
            if not group:
                continue
            print(f"\n=== {title} ===")
            for r in group:
                print(f"\n### {r['name']}")
                for line in r["details"]:
                    print(line)
                if r.get("output"):
                    print(r["output"])
        return 0 if not bad else 1

    suite = unittest.TestSuite()
    loader = unittest.TestLoader()
    for n in names:
        suite.addTests(loader.loadTestsFromName(f"{PKG}.{n}"))
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    print(f"墙钟 {time.perf_counter() - t0:.1f}s")
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())
