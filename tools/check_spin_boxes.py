"""快速检查：软件里哪些数字输入框还没去掉「上下箭头」和「滚轮改数字」。

两种检查方式：
  1. 静态扫描（默认）：用 AST 找出所有 QSpinBox / QDoubleSpinBox 的实例化点，
     报告是否已被统一替换成 PlainSpinBox（无箭头、滚轮不改数字）。
     _NumBox 是 QLineEdit 子类，天生无箭头且滚轮不改值，列为「无需处理」。
  2. 运行时扫描（--runtime）：离屏构造 MainWindow，遍历所有 QAbstractSpinBox
     实例，报告 buttonSymbols / wheelEvent 是否已处理。

运行：
  .venv\\Scripts\\python.exe tools/check_spin_boxes.py            # 静态
  .venv\\Scripts\\python.exe tools/check_spin_boxes.py --runtime   # 静态+运行时
"""
from __future__ import annotations

import ast
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "rwmap"
SKIP_DIRS = {"__pycache__", ".git", "GitHub开源版"}

# 已经是「无箭头 / 滚轮不改数字」的封装类
SAFE_CLASSES = {"PlainSpinBox", "PlainDoubleSpinBox"}
SPIN_CLASSES = {"QSpinBox", "QDoubleSpinBox", "QAbstractSpinBox"}


def _iter_py_files():
    for path in SRC.rglob("*.py"):
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        yield path


def static_scan():
    """返回 (待改列表, 已安全列表, 无需处理列表)，元素为 (file, line, desc)。"""
    todo, safe, skip = [], [], []
    for path in _iter_py_files():
        # 只守护应用源码；tests/probe 里为对照而实例化原生 SpinBox 是合法的
        rel_parts = path.relative_to(ROOT).parts
        if len(rel_parts) > 1 and rel_parts[1] in {"tests", "probe"}:
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except (SyntaxError, UnicodeDecodeError):
            continue
        rel = path.relative_to(ROOT).as_posix()
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            fn = node.func
            if isinstance(fn, ast.Name):
                name = fn.id
            elif isinstance(fn, ast.Attribute):
                name = fn.attr
            else:
                continue
            if name in SAFE_CLASSES:
                safe.append((rel, node.lineno, name))
            elif name in SPIN_CLASSES:
                todo.append((rel, node.lineno, name))
            elif name == "_NumBox":
                skip.append((rel, node.lineno, "QLineEdit 子类，无需处理"))
    return todo, safe, skip


def runtime_scan():
    """离屏构造主窗口，报告仍未关箭头 / 未禁滚轮的 spinbox 实例。"""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, str(ROOT))
    from PySide6.QtWidgets import QApplication, QAbstractSpinBox
    from rwmap.app.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    w = MainWindow(auto_open=False)
    app.processEvents()

    results = []
    for spin in w.findChildren(QAbstractSpinBox):
        cls = type(spin).__name__
        buttons = spin.buttonSymbols()
        has_buttons = buttons != QAbstractSpinBox.NoButtons
        # wheel 是否被禁：看 wheelEvent 是否为基类默认实现（未被子类重写）
        wheel_overridden = type(spin).wheelEvent is not QAbstractSpinBox.wheelEvent
        ok = (not has_buttons) and wheel_overridden
        results.append((cls, not has_buttons, wheel_overridden, ok))
    return results


def main():
    todo, safe, skip = static_scan()
    print("=== 静态扫描：需要改的 QSpinBox / QDoubleSpinBox 实例化点 ===")
    if todo:
        for rel, line, name in sorted(todo):
            print(f"  [待改] {rel}:{line}  {name}()")
    else:
        print("  （无）—— 全部已使用 PlainSpinBox 封装")
    print(f"\n  已安全(Plain*): {len(safe)} 处；无需处理(_NumBox): {len(skip)} 处")

    runtime_bad = 0
    if "--runtime" in sys.argv:
        print("\n=== 运行时扫描：MainWindow 内所有数字输入框 ===")
        results = runtime_scan()
        bad = [r for r in results if not r[3]]
        runtime_bad = len(bad)
        for cls, no_buttons, wheel_off, ok in results:
            flag = "OK" if ok else "待改"
            print(f"  [{flag}] {cls:20} 无箭头={no_buttons}  滚轮已禁={wheel_off}")
        print(f"\n  合计 {len(results)} 个，待改 {len(bad)} 个"
              "（注：对话框内的输入框需打开对话框才可见，以静态扫描为准）")

    need = len(todo) + runtime_bad
    print("\n=== 结论 ===")
    print("需要修改" if need else "无需修改", f"（{need} 处）")
    return 0 if need == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
