"""逐观测步骤的经济证据分类（Stage 6.21 · F-148）。

旧实现（≤1.0.32）把"单位净值与累计净值同比例跳变"当作拆分签名，比例不在标准
因子集合里就丢弃该观测（split_unproven）。这条规则把两类完全不同的东西混在一起：

1) 结构比例字段：不少供应商的累计净值是单位净值的缩放副本（acc = k·unit），
   于是**任何**一天都满足"同比例"，一次真实大涨（+13%）也会被判成"未证实拆分"。
   实测 128 条被丢观测里 122 条的 growth_pct 与单位净值环比一致 —— 它们是真实行情。
2) 真实公司行为：拆分/折算会让单位净值腰斩、累计净值同步腰斩，而供应商
   growth_pct 通常是 0（已复权）或与跌幅一致（未复权），单看比例无法区分。

本模块把一步（prev → cur）分成五类证据，并给出明确的处理决定：

    VERIFIED_CORPORATE_ACTION      已登记事件（fund_corporate_action），按经济式结算
    VERIFIED_MARKET_MOVE           有独立来源印证（目前只在调用方显式给出时使用）
    VENDOR_CONSISTENT              同一供应商的两个字段互相印证（growth 与单位净值环比
                                   一致，或标准拆分因子 + growth 显示当日无经济收益）。
                                   非独立证据，但足以判定"这一步不是未证实跳变"
    CONFLICT                       两个字段互相矛盾（growth 与净值环比不同幅）
    INSUFFICIENT_EVIDENCE          缺 growth、单步幅度极端且无公告、或比例可疑

处理决定（decision）：
    use_event        按事件经济式结算
    use_growth       按供应商 growth 计入
    zero_split       标准拆分的 0 收益
    drop_unconfirmed 不进收益序列，留证据、窗口标记不可确认
    normal           不涉及拆分/事件，走原有 growth/净值还原路径

硬规则（与任务书 §4.1 一致）：

* 真实涨跌确认保留：growth 与净值环比一致时一律按行情计入，不再当拆分删除。
* 真实分红/拆分按经济式：只有已登记事件（含公告验证）才允许用现金/份额倍数结算。
* 冲突/未证实保留原记录并隔离不确定收益：NAV 行一条不删，只是不把无法确认的
  区间记成 0 收益或连续低风险；窗口累计 unconfirmed/conflict 步数，指标层据此
  标记 return_evidence 并退出正式资格。
* 不根据 prev_nav/nav 反推出"恰好 0"的拆分，不机械恢复价格涨跌，不把缺失补 0。
"""
from __future__ import annotations

from dataclasses import dataclass, field

# 证据类别（写进 nav_step_evidence.step_class，也是报告口径）
VERIFIED_CORPORATE_ACTION = "VERIFIED_CORPORATE_ACTION"
VERIFIED_MARKET_MOVE = "VERIFIED_MARKET_MOVE"
DERIVED_LEVEL = "DERIVED_LEVEL"
VENDOR_CONSISTENT = "VENDOR_CONSISTENT"
CONFLICT = "CONFLICT"
INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"

# 处理决定
USE_EVENT = "use_event"
USE_GROWTH = "use_growth"
USE_LEVEL = "use_level"
ZERO_SPLIT = "zero_split"
DROP_UNCONFIRMED = "drop_unconfirmed"
NORMAL = "normal"

# 单步幅度超过该阈值且没有已登记事件时，一律不进入正式收益链。
# 纯债基金单日 +221%（013835 2026-10-09 单位净值 1.004 → 3.2275）在经济学上
# 只能是净值单位修订/份额合并/代码映射错误，必须有公告或独立来源才可采信。
EXTREME_STEP_ABS = 0.50
# 极端步判定只在"短间隔"内成立：跨 30 天以上的区间收益可能是真实累计涨幅。
EXTREME_STEP_MAX_GAP_DAYS = 30
# growth 与净值环比的一致容差（小数）。四舍五入到 0.01% 的报价 + 两位 growth
# 的舍入误差在 0.15pp 以内；随幅度放宽到 10%。
GROWTH_TOL_ABS = 0.0015
GROWTH_TOL_REL = 0.10
# 报价单位切换（元/份 → 元/百份）：货币 ETF、场内债基常把面值从 1 元改成 100 元，
# 单位净值整体 ×100，经济收益为 0。比例接近 10^k（k=1..3）且 growth 显示当日无
# 收益时按 0 收益处理，不能按 +9900% 计入，也不能当"未证实拆分"整段丢弃。
SCALE_TOL = 0.02


def is_scale_factor(ratio: float | None) -> bool:
    if not ratio or ratio <= 0:
        return False
    for k in (1, 2, 3):
        for base in (10.0 ** k, 10.0 ** -k):
            if abs(ratio - base) / base <= SCALE_TOL:
                return True
    return False


@dataclass
class StepEvidence:
    step_class: str
    decision: str
    reason: str
    ratio: float | None
    level_pct: float | None
    growth_pct: float | None
    gap_days: int
    extra: dict = field(default_factory=dict)

    def as_row(self) -> dict:
        return {"step_class": self.step_class, "decision": self.decision,
                "reason": self.reason, "ratio": self.ratio,
                "level_pct": self.level_pct, "growth_pct": self.growth_pct,
                "gap_days": self.gap_days, **self.extra}


def _growth_agrees(growth: float | None, level: float | None) -> bool:
    if growth is None or level is None:
        return False
    return abs(growth - level) <= max(GROWTH_TOL_ABS, GROWTH_TOL_REL * abs(level))


def classify_step(*, prev_date: str, cur_date: str, unit_prev: float | None,
                  unit_cur: float | None, acc_prev: float | None,
                  acc_cur: float | None, growth_pct: float | None,
                  ratio: float | None, split_kind: str | None,
                  has_event: bool = False) -> StepEvidence:
    """对一步做证据分类。ratio/split_kind 由调用方用 window.split_ratio/split_kind 计算。"""
    from datetime import date as _date
    try:
        gap = (_date.fromisoformat(cur_date) - _date.fromisoformat(prev_date)).days
    except ValueError:
        gap = 0
    level = None
    if unit_prev and unit_cur:
        level = unit_cur / unit_prev - 1.0
    growth = (growth_pct / 100.0) if growth_pct is not None else None

    if has_event:
        return StepEvidence(VERIFIED_CORPORATE_ACTION, USE_EVENT, "registered_event",
                            ratio, level, growth_pct, gap)

    split_like = ratio is not None and abs(ratio - 1.0) > 0.05
    if not split_like:
        return StepEvidence(VENDOR_CONSISTENT, NORMAL, "no_split_signature",
                            ratio, level, growth_pct, gap)

    if is_scale_factor(ratio) and (growth is None or abs(growth) <= 0.10):
        # 报价单位整体 ×10/×100 且供应商 growth 显示当日无收益：经济收益 0。
        # 必须在极端步之前判定：货币 ETF 的 1 元→100 元会被 |level|>50% 当成
        # 极端跳变，若按极端处理会整段隔离，把正常货币基金变成"不可计算"。
        return StepEvidence(VENDOR_CONSISTENT, ZERO_SPLIT, "scale_factor_flat",
                            ratio, level, growth_pct, gap)

    extreme = (level is not None and abs(level) > EXTREME_STEP_ABS
               and gap <= EXTREME_STEP_MAX_GAP_DAYS)
    if extreme:
        # 极端台阶先于一切字段一致性判断：013835 的 growth(+221.46) 与净值环比
        # 完全一致，但纯债基金单日 3.2 倍只可能是单位修订/份额合并/映射错误。
        # 字段互相印证只证明"供应商内部一致"，不证明经济上成立。
        return StepEvidence(INSUFFICIENT_EVIDENCE, DROP_UNCONFIRMED,
                            "extreme_level_shift_no_event", ratio, level,
                            growth_pct, gap)

    if split_kind == "clean":
        # 标准整数/半整数因子。供应商 growth 显示"当日无经济收益"→ 0 收益；
        # growth 与跌幅同幅，说明这份报价未做拆分复权（growth 直接用单位净值算），
        # 经济收益仍是 0 —— 记 -50% 会把拆分当亏损；只有 growth 与因子既不同幅也
        # 不为零时才无法解释，保留原记录并隔离。
        if growth is None or abs(growth) <= 0.001:
            return StepEvidence(VENDOR_CONSISTENT, ZERO_SPLIT,
                                "clean_factor_flat_growth", ratio, level, growth_pct, gap)
        if _growth_agrees(growth, level):
            return StepEvidence(VENDOR_CONSISTENT, ZERO_SPLIT,
                                "clean_factor_growth_unadjusted",
                                ratio, level, growth_pct, gap)
        return StepEvidence(CONFLICT, DROP_UNCONFIRMED, "growth_disagrees_level",
                            ratio, level, growth_pct, gap)

    # 比例不像任何标准因子：可能是净值修订、份额转换或数据错误。growth 与净值
    # 环比一致时按真实行情计入（旧实现这里整段丢弃，128 条里 122 条是真实涨跌）。
    if _growth_agrees(growth, level):
        return StepEvidence(VENDOR_CONSISTENT, USE_GROWTH, "growth_matches_level",
                            ratio, level, growth_pct, gap)
    # growth 缺失时无法证实这是行情还是未复权拆分：保留原记录、隔离该步收益，
    # 不按净值差猜（Stage 6.21 §F-148：未证实的跳变留在原处，不得进收益链）。
    if growth is None:
        return StepEvidence(INSUFFICIENT_EVIDENCE, DROP_UNCONFIRMED,
                            "split_like_growth_missing", ratio, level, growth_pct, gap)
    # growth 恒为 0 但净值跳了 >5%：既是"未复权拆分"也是"growth 占位"，两种解释
    # 都无法排除，一律隔离（clean 因子已在上面单独按 0 收益处理）。
    if abs(growth) <= 0.001:
        return StepEvidence(INSUFFICIENT_EVIDENCE, DROP_UNCONFIRMED,
                            "split_unproven_pseudo_zero_growth", ratio, level, growth_pct, gap)
    return StepEvidence(CONFLICT, DROP_UNCONFIRMED, "growth_disagrees_level",
                        ratio, level, growth_pct, gap)


def tolerance_note() -> dict:
    return {"growth_tol_abs": GROWTH_TOL_ABS, "growth_tol_rel": GROWTH_TOL_REL,
            "extreme_step_abs": EXTREME_STEP_ABS,
            "extreme_step_max_gap_days": EXTREME_STEP_MAX_GAP_DAYS}
