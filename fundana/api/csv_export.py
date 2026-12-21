"""把当前榜单导出成 CSV。

导出口径（Stage 6.14 起写清楚，避免和页面列混淆）：
* 行 = 当前筛选 + 当前排序的**全部行**（最多 MAX_ROWS 行），不是当前分页；
* 列 = RANKING_COLUMNS 的**全部字段**，与页面「核心视图/全部字段」的列选择无关；
* 表头带单位（如 "1年年化(%)"），小数比率统一换算成百分点，缺失写空串；
* 页面上的 Sortino/Calmar 会按 CAPS 截断并标 *，CSV 写原始值不截断。

约定：
* UTF-8 带 BOM —— Excel 直接双击不乱码；
* 代码列按文本写出（000003 不会被 Excel 变成 3）；
* 缺失写空串，不写 0、不写 "--"，避免和真实 0 混淆；
* 浮点用 %.10g，去掉 0.04919182865403782 这种二进制尾巴。
"""
from __future__ import annotations

import csv
import io

from .. import db

BOM = "\ufeff"
MAX_ROWS = 5000


def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, float):
        return "%.10g" % value
    s = str(value)
    # EXPORT-01：用户文本/备注进入 CSV 时防公式注入（只对字符串首字符处理，
    # 负数仍是数字类型，不会走到这里）。
    if s[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + s
    return s


def _to_pct(value):
    """小数比率 -> 百分点（0.0492 -> 4.92），缺失仍是空。"""
    return None if value is None else value * 100


def build(columns, rows: list[dict]) -> bytes:
    """columns = [(字段名, 表头文字[, 转换函数])]，按给定顺序输出。

    转换函数只做单位换算（小数比率 -> 百分点），不做四舍五入，
    以免导出的数字和页面看到的对不上。
    """
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow([c[1] for c in columns])
    for row in rows:
        cells = []
        for col in columns:
            value = row.get(col[0])
            if len(col) > 2 and col[2] is not None:
                value = col[2](value)
            cells.append(_cell(value))
        writer.writerow(cells)
    return (BOM + buf.getvalue()).encode("utf-8")


def filename(prefix: str, suffix: str = "") -> str:
    stamp = db.today_cn().replace("-", "")
    tail = ("_" + suffix) if suffix else ""
    return "%s%s_%s.csv" % (prefix, tail, stamp)


RANKING_COLUMNS = [
    ("rank", "排名"),
    ("fcode", "基金代码"),
    ("name", "基金名称"),
    ("style_label", "风格"),
    ("formal_score", "正式分"),
    ("rank_score", "排序分"),
    ("confidence", "数据质量分"),
    ("nav_date", "净值日期"),
    ("metric_end_date", "指标截止日"),
    ("metric_stale", "指标落后有效净值日"),
    # Stage 6.18 §5.3：这一列说明"指标值来自哪里"——已发布快照 / 快照但库内已修订 /
    # 该次发布没有快照只能用实时值。缺了它，导出表就无法证明自己不是新数配旧分。
    ("metric_state", "指标口径"),
    ("day_pct", "最新日涨跌(%)"),   # 已是百分点，不能再乘 100
    ("annual_1y", "1年年化(%)", _to_pct),
    ("sharpe_1y", "夏普"),
    ("raw_sharpe_1y", "夏普(原始值)"),
    ("ratio_sharpe_text", "夏普显示口径"),
    ("ratio_sharpe_reliability", "夏普可靠性"),
    ("sortino", "索提诺"),
    ("raw_sortino", "索提诺(原始值)"),
    ("ratio_sortino_text", "索提诺显示口径"),
    ("ratio_sortino_reliability", "索提诺可靠性"),
    ("calmar", "卡玛"),
    ("raw_calmar", "卡玛(原始值)"),
    ("ratio_calmar_text", "卡玛显示口径"),
    ("ratio_calmar_reliability", "卡玛可靠性"),
    ("mdd_1y", "1年最大回撤(%)", _to_pct),
    ("positive", "日胜率(%)"),
    ("flat", "持平日占比(%)"),
    ("non_negative", "非负日占比(%)"),
    ("mdd_3y", "3年最大回撤(%)", _to_pct),
    ("annual_3y", "3年年化(%)", _to_pct),
    ("fund_mdd_3y", "3年最大回撤(基金指标,%)", _to_pct),
    ("vol_3y", "3年年化波动(%)", _to_pct),
    ("sharpe_3y", "3年夏普"),
    ("coverage_ratio_3y", "3年窗口覆盖率"),
    ("is_full_3y", "3年窗口完整"),
    ("annual_5y", "5年年化(%)", _to_pct),
    ("fund_mdd_5y", "5年最大回撤(基金指标,%)", _to_pct),
    ("vol_5y", "5年年化波动(%)", _to_pct),
    ("sharpe_5y", "5年夏普"),
    ("coverage_ratio_5y", "5年窗口覆盖率"),
    ("is_full_5y", "5年窗口完整"),
    ("worst_rolling90d", "最差滚动90日(%)"),
    ("tail_completeness", "尾部完整度"),
    ("asset_scale_billion", "家族规模(亿)"),
    ("share_scale_billion", "当前份额规模(亿)"),
    ("manager_tenure_min_days", "现任经理最短任职(天)"),
    ("metric_comparable", "指标可比"),
    ("metric_flags", "指标不可比旗标",
     lambda v: ",".join(v) if isinstance(v, list) else v),
    ("risk_status", "风险门状态"),
    ("risk_blocked", "风险门拦截"),
    ("risk_flags", "风险旗标",
     lambda v: ",".join(v) if isinstance(v, list) else v),
    ("holdings_state", "持仓证据状态"),
    ("holdings_label", "持仓证据结论"),
    ("unknown_constraints", "待核约束",
     lambda v: ",".join(v) if isinstance(v, list) else v),
    ("violated_constraints", "已超限约束",
     lambda v: ",".join(v) if isinstance(v, list) else v),
    ("recurring_fee_pct", "持续计提费(%)"),
    ("cost_1y_pct", "持有1年总成本(%)"),
    ("cost_3y_pct", "持有3年总成本(%)"),
    ("cost_5y_pct", "持有5年总成本(%)"),
    ("redemption_1y_pct", "持有满1年赎回费(%)"),
    ("lockup_days", "最短持有期(天)"),
    ("lockup_label", "持有期类型"),
    ("family_members", "家族份额数"),
]


def _risk_cn(value):
    return {"ok": "通过", "watch": "关注", "blocked": "未通过"}.get(value, value)


# EXPORT-01：默认核心导出，与页面「核心 10 列」同列/同单位/同版本，
# 专业全字段仍走 RANKING_COLUMNS（独立 view=full）。
RANKING_CORE_COLUMNS = [
    ("publication_generation", "正式榜版本(Gen)"),
    ("publication_id", "publication_id"),
    ("rank", "排名"),
    ("fcode", "基金代码"),
    ("name", "基金名称"),
    ("style_label", "风格"),
    ("ret_3m_pct", "近3月累计(%)"),
    ("ret_1y_pct", "近1年累计(%)"),
    ("mdd_1y", "1年最大回撤(%)", _to_pct),
    ("cost_1y_pct", "1年持有成本(%)"),
    ("buyable_label", "可投"),
    ("risk_status", "风险状态", _risk_cn),
    ("holdings_label", "持仓证据结论"),
    ("nav_date", "净值日"),
    ("metric_end_date", "指标截止日"),
    ("nav_as_of", "榜单净值日"),
    ("metric_as_of", "榜单指标日"),
]

WATCHLIST_COLUMNS = [
    # D-154：自选导出与页面同源，分组/备注在前（用户自己写的内容优先），
    # 指标列只导出页面上真正展示的那几列，不把 60 列榜单字段抄过来。
    ("fcode", "基金代码"),
    ("name", "基金名称"),
    ("type_text", "类型"),
    ("style_label", "风格"),
    ("group_name", "分组"),
    ("note", "备注"),
    ("added_at", "加入时间"),
    ("updated_at", "最后修改"),
    ("ret_3m_pct", "近3月累计(%)"),
    ("ret_1y_pct", "近1年累计(%)"),
    ("mdd_1y_dec", "1年最大回撤(%)", _to_pct),
    ("cost_1y_pct", "持有1年总成本(%)"),
    ("recurring_fee_pct", "持续计提费(%)"),
    ("purchase_fee_pct", "1万档申购费(%)"),
    ("cost_basis", "成本依据"),
    ("buyable_label", "可申购"),
    ("metric_as_of", "指标截止日"),
    ("nav_date", "最新净值日"),
]

LOCKED_COLUMNS = [
    ("rank", "排名"),
    ("fcode", "基金代码"),
    ("name", "基金名称"),
    ("style_label", "风格"),
    ("lockup_label", "持有期类型"),
    ("effective_days", "最短持有期(天)"),
    ("next_open_date", "下次开放日"),
    ("hint", "开放状态"),
    ("annual_1y_pct", "1年年化"),
    ("sharpe_1y", "夏普"),
    ("mdd_1y_pct", "1年最大回撤"),
    ("positive_1y_pct", "日胜率"),
    ("ret_1w_pct", "近1周"),
    ("ret_1m_pct", "近1月"),
    ("ret_3m_pct", "近3月"),
    ("ret_6m_pct", "近6月"),
    ("scale_billion", "家族规模(亿)"),
    ("recurring_fee_pct", "持续计提费(%)"),
    ("cost_1y_pct", "持有1年总成本(%)"),
    ("cost_3y_pct", "持有3年总成本(%)"),
    ("cost_5y_pct", "持有5年总成本(%)"),
    ("redemption_1y_pct", "持有满1年赎回费(%)"),
]
