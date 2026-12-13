"""Stage 6.18 §11：移动端榜单卡片视图（390px 下收益/回撤/可申购必须同屏可读）。

任务书 §10/§11 的原始问题：窄屏只裁列不换布局，七列数字表仍被挤出 390px 视口，
可申购列用户根本读不到。本测试锁定三件事：
1. 窄屏（≤760px 且未开「全部字段」）走卡片布局，不再输出 <table>；
2. 卡片里 1 年收益 / 最大回撤 / Sharpe / 申赎 四项都在（申赎标签见 Stage 6.19：
3. 卡片复用既有格式化与状态（fmtPct / fmtRatio / rankPeriodCell / state.compareCodes），
   不另造一套；Stage 6.19（D-124）起比率显示改由后端 ratio 三态决定，
   卡片与桌面表格共用同一收益口径函数（F-132：472007 的 2.97 vs 2.98 错位）。
"""
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
APP = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
CSS = (ROOT / "web" / "styles.css").read_text(encoding="utf-8")


def _fn(name):
    m = re.search(r"function %s\(" % re.escape(name), APP)
    assert m, "缺少函数 %s" % name
    rest = APP[m.start():]
    end = rest.find("\nfunction ")
    return rest if end < 0 else rest[:end]


class MobileCardLayoutTest(unittest.TestCase):
    def test_narrow_dispatch_before_table(self):
        body = _fn("rankTable")
        self.assertIn("ctx.narrow && !state.rankAllCols", body, "窄屏必须走卡片分派")
        self.assertIn("return rankCards(", body, "窄屏分派必须调用 rankCards")
        # 分派必须早于表头构造，否则仍然先渲染表格
        self.assertLess(body.index("return rankCards("), body.index("<thead>"))

    def test_cards_cover_core_metrics(self):
        body = _fn("rankCard")
        for label in ("近1年", "最大回撤", "Sharpe", "申赎"):
            self.assertIn(label, body, "卡片必须显示 %s" % label)
        self.assertIn("buyableInner(r)", body, "可申购必须复用 buyableInner，不能另写判断")
        # buyableInner 返回 {html,title}；误把它当字符串拼进模板会显示 [object Object]
        helper = _fn("rankMetricCell")
        self.assertIn('typeof spec === "object"', helper, "rankMetricCell 必须识别 {html,title} 对象")
        self.assertNotIn('+ html + "</b>"', helper.replace('spec.html : spec', ''), "不得直接拼未解包的对象")
        self.assertIn("fmtPct(r.mdd_1y)", body, "回撤按既有小数→百分比口径渲染")
        self.assertIn('fmtRatio(r, "sharpe")', body, "Sharpe 必须走 ratio 三态，不得自己猜截断")
        self.assertNotIn("fmtCap", body, "旧 fmtCap 用 |v|>=cap 反推截断，已废弃")
        self.assertIn("rankPeriodCell(ctx, r.ret_1y_pct, r.annual_1y)", body,
                      "卡片收益必须与桌面表格同一口径（F-132）")
        self.assertIn("rankPeriodLabel(ctx,", body, "卡片标签必须跟随收益口径")

    def test_cards_reuse_compare_state(self):
        body = _fn("rankCard")
        self.assertIn("state.compareCodes", body, "对比勾选必须读 state.compareCodes")
        self.assertNotIn("state.compare.", body, "state.compare 不是真实字段")
        self.assertIn("toggleCompare(this.dataset.code)", body)
        self.assertIn("#/fund/", body, "卡片必须能进详情")

    def test_cards_have_caption_and_empty_state(self):
        body = _fn("rankCards")
        self.assertIn('notice("暂无数据")', body)
        self.assertIn("全部字段", body, "必须说明完整表格的入口")

    def test_desktop_table_still_rendered(self):
        body = _fn("rankTable")
        self.assertIn("<thead><tr>", body, "桌面端仍输出表格")
        self.assertIn("rankVisibleColumns(ctx)", body)

    def test_css_defines_card_layout(self):
        for sel in (".rank-cards", ".rc-metrics", ".rc-actions"):
            self.assertIn(sel, CSS, "缺少样式 %s" % sel)
        self.assertIn("max-width: 380px", CSS, "≤380px 需降为单列，避免数字挤压")


if __name__ == "__main__":
    unittest.main()
