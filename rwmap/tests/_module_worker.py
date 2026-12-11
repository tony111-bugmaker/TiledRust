"""在独立子进程里跑一个测试模块，按行输出一条 JSON 结果。

由 ``run_impacted.py --jobs N`` 使用。Qt 测试在解释器关闭阶段偶发崩溃
（Git Bash 里表现为 exit 127、测试本身却全 OK），所以这里跑完直接
``os._exit`` 跳过解释器收尾；测试输出先写进内存再随 JSON 一起回传。
"""
from __future__ import annotations

import io
import json
import os
import sys
import time
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

MARKER = "__RWMAP_TEST_RESULT__"
BEGIN = "__RWMAP_TEST_BEGIN__"
END = "__RWMAP_TEST_END__"


class ProgressResult(unittest.TextTestResult):
    """逐用例向 stdout 打开始/结束标记，父进程据此定位超时卡在哪一条。"""

    def startTest(self, test):
        super().startTest(test)
        sys.stdout.write(BEGIN + "\t" + test.id() + "\n")
        sys.stdout.flush()

    def stopTest(self, test):
        super().stopTest(test)
        sys.stdout.write(END + "\t" + test.id() + "\n")
        sys.stdout.flush()


def _brief(pairs, limit=4):
    out = []
    for test, text in pairs[:limit]:
        out.append(f"{test}: {str(text).strip()[-400:]}")
    if len(pairs) > limit:
        out.append(f"... 另有 {len(pairs) - limit} 条")
    return out


def main(argv=None) -> int:
    argv = sys.argv if argv is None else argv
    if len(argv) != 2:
        print("usage: _module_worker MODULE", file=sys.stderr)
        return 2
    name = argv[1]

    # 每个 MainWindow 都会自动启动 8765 端口的本地 AI 控制服务；并行时多个
    # 进程抢同一个端口，HTTP 请求会打到别的进程持有的文档上。除本地服务
    # 专项测试外，其余模块统一禁用启动（只改测试进程，不动产品代码）。
    if not name.endswith("test_local_service"):
        from rwmap.app.local_service import LocalControlService
        LocalControlService.start = lambda self: False

    t0 = time.perf_counter()
    stream = io.StringIO()
    result = unittest.TextTestRunner(
        stream=stream, verbosity=0, resultclass=ProgressResult).run(
            unittest.defaultTestLoader.loadTestsFromName(name))
    payload = {
        "name": name,
        "tests": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "skipped": len(result.skipped),
        "ok": result.wasSuccessful(),
        "duration": round(time.perf_counter() - t0, 2),
        "details": _brief(result.failures) + _brief(result.errors),
        "output": stream.getvalue()[-1200:],
    }
    sys.stdout.write(MARKER + json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0 if payload["ok"] else 1)


if __name__ == "__main__":
    main()
