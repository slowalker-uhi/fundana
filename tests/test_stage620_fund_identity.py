"""基金详情身份行回归（Stage 6.20 / F-155）。

背景：server.py 的 _fund() 先用 `row` 查 fund 身份行，随后

    for row in metrics:
        row["ratio"] = ...

把 `row` 重绑成「最后一个周期的指标行」，于是响应里的 data.fund 变成指标行
（period_days / annual_dec …），前端拿不到 name / type_text，只能退回别处取身份。
这是纯变量遮蔽 bug，没有异常、没有日志，只有对返回体断言才能抓住。

这里用两种断言：
  1. 静态：源码里不再出现 `for row in metrics`，且 `"fund": dict(row)` 仍在；
  2. 结构化：解析 server.py 的 _fund 函数体，确认 metrics 循环变量名不是 row。
"""
from __future__ import annotations

import ast
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SERVER = REPO / "fundana" / "api" / "server.py"


class FundIdentityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.src = SERVER.read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.src)

    def _fund_func(self) -> ast.FunctionDef:
        for node in ast.walk(self.tree):
            if isinstance(node, ast.FunctionDef) and node.name == "_fund":
                return node
        raise AssertionError("server.py 里找不到 _fund")

    def test_no_shadowing_loop_variable(self):
        func = self._fund_func()
        offenders = []
        for node in ast.walk(func):
            if not isinstance(node, ast.For):
                continue
            target = node.target
            if isinstance(target, ast.Name) and target.id == "row":
                iter_src = ast.get_source_segment(self.src, node.iter) or ""
                if "metrics" in iter_src:
                    offenders.append(iter_src)
        self.assertEqual(offenders, [],
                         "metrics 循环不得复用 row 变量，否则 data.fund 会变成指标行")

    def test_fund_key_is_identity_row(self):
        self.assertIn('"fund": dict(row)', self.src,
                      "详情响应必须用 fund 身份行填充 data.fund")
        self.assertIn("for metric_row in metrics:", self.src,
                      "指标循环变量应显式命名，避免遮蔽身份行")

    def test_ratio_view_still_attached(self):
        func = self._fund_func()
        has_ratio = any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr == "view"
            for node in ast.walk(func)
        )
        self.assertTrue(has_ratio, "每个周期的 ratio 视图必须继续挂上（reliability.view）")


if __name__ == "__main__":
    unittest.main()
