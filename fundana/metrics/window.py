"""窗口选取：按业务日切片，另取边界锚点用于计算真实时间跨度。"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Sequence

from . import contract, evidence


@dataclass
class NavRow:
    nav_date: str
    unit_nav: float | None
    acc_nav: float | None
    growth_pct: float | None


@dataclass
class Window:
    period_days: int
    rows: list[NavRow]
    anchor_date: str | None            # 窗口起点之前的最后一个观测（用于 D 与覆盖判断）
    end_date: str
    start_date: str
    missing_growth: int = 0
    proxy_rows: int = 0
    max_gap_days: int = 0
    median_gap_days: float | None = None
    p75_gap_days: float | None = None
    min_points_used: int | None = None
    anchor_row: "NavRow | None" = None
    reconstructed_rows: int = 0
    reasons: list[str] = field(default_factory=list)
    # F-46（Stage 6.8）：收益序列的真实起点，以及"无法还原而被丢弃"的观测数。
    # span_days 用的是窗口边界锚点；一旦没有锚点，它就退化成"首行→末行"，
    # 而收益序列可能含首行相对窗口外基期的涨幅 —— 分子描述的区间比 D 长，
    # 年化会被系统性放大。return_span_days 只覆盖真正进入收益序列的那一段。
    base_date: str | None = None
    dropped_obs: int = 0
    # F-46：收益序列每一行对应的观测日（与 returns 等长）。丢弃观测后 returns 会比
    # rows 短，任何"按下标对齐 rows"的代码都必须改用这份日期清单。
    return_dates: list[str] = field(default_factory=list)
    # F-46 §6.3（Stage 6.9）：拆分证据分两档。clean = 比例落在整数折算因子上
    # （1 拆 2、1 拆 1.5、份额折算 1:1.0x 等），可以按 0 收益处理；
    # unproven = 单位与累计同比例跳变，但比例不像任何标准因子（可能是修订、
    # 份额转换或数据错误），这时"记 0"只是保守选择，必须让调用方看得见。
    split_events: int = 0
    split_unproven: int = 0
    # F-94（Stage 6.17）：真实公司行为事件进入收益链的行数，以及事件表里有、
    # 但区间内没有对应观测而被孤立的条数。没有这两个数字，"已接事件"无法证伪。
    event_returns: int = 0
    events_applied: int = 0
    events_orphan: int = 0
    # F-148（Stage 6.21）：逐观测步骤的经济证据分类。unconfirmed/conflict 步数不是
    # 装饰性计数：它们决定这个窗口的收益与风险能不能进入正式链路（engine 写
    # return_evidence，screen 据此退出资格）。step_evidence 只保留异常步骤
    # （拆分签名/极端跳变/被丢观测），正常日不入库。
    unconfirmed_steps: int = 0
    conflict_steps: int = 0
    market_move_rows: int = 0
    split_zero_rows: int = 0
    level_derived_rows: int = 0
    # 2026.12.3：未登记事件、由 Δacc−Δnav 推出的分配行数；它参与经济收益，
    # 但证据等级低于已登记事件，必须在 UI/接口标记为 partial。
    distribution_inferred_rows: int = 0
    # 2026.12.3 审计补充：部分 LOF/特殊复权基金的 acc 序列不满足“累计=单位+累计分红”
    # 的加法模型，逐日 Δacc−Δnav 会造出上百次假分红。整窗检测到高频候选时拒绝推断，
    # 退回供应商 growth 链并标 partial，避免把模型不成立的基金算出巨额假收益。
    distribution_model_rejected: bool = False
    evidence_counts: dict[str, int] = field(default_factory=dict)
    step_evidence: list[dict] = field(default_factory=list)

    @property
    def n(self) -> int:
        return len(self.rows)

    @property
    def span_days(self) -> int:
        first = self.anchor_date or self.rows[0].nav_date
        return (date.fromisoformat(self.rows[-1].nav_date) - date.fromisoformat(first)).days

    # 注意：`max_gap_days` 是 dataclass 字段，由 build_window 在扫描窗口时写入
    # （包含边界锚点到首行的间隔）。F-66 复用它判断"跨缺口回撤"，不要再加同名
    # property —— dataclass 初始化会给字段赋值，property 没有 setter 会直接崩。

    @property
    def obs_freq_days(self) -> float | None:
        """平均观测间隔（自然日）。日频基金约 1.4，周频约 7。"""
        if len(self.rows) < 2:
            return None
        return round(self.span_days / (len(self.rows) - 1), 3)

    @property
    def return_span_days(self) -> int:
        """收益序列真实跨度：首个收益的基期日 -> 最后一个观测日。"""
        if not self.rows:
            return 0
        first = self.base_date or self.anchor_date or self.rows[0].nav_date
        return (date.fromisoformat(self.rows[-1].nav_date) - date.fromisoformat(first)).days


def min_points(period_days: int) -> int:
    floor = contract.MIN_POINTS_FLOOR_SHORT if period_days <= 7 else contract.MIN_POINTS_FLOOR_DEFAULT
    expected = round(period_days * contract.TRADING_DAYS_PER_YEAR / 365)
    return max(floor, -(-int(expected * contract.MIN_POINTS_RATIO * 100) // 100))


def max_gap(period_days: int, cap: int | None = None) -> int:
    """窗口内允许的最大观测间隔。

    P1-7：自动值（period//3，7~45 天）对 1 年窗口给到 45 天，等于把"停牌两个月"
    也当成连续序列；config risk.max_gap_days 写的是 14 却从未生效。现在配置是上限，
    只能收紧不能放宽（与 min_points 的"只放宽不收紧"相反，因为放宽会制造伪连续）。
    实测全库 8281 只债基一年内最大间隔 p50=11（春节）、p99=14，收紧到 14 只影响 16 只。
    """
    auto = min(45, max(period_days // 3, 7))
    if cap is None or int(cap) <= 0:
        return auto
    return min(auto, int(cap))


def build_window(series: Sequence[NavRow], period_days: int, as_of: str,
                 coverage_grace_days: int = 7, max_gap_days: int | None = None) -> Window:
    """series 必须按 nav_date 升序，且只含 <= as_of 的观测。"""
    rows_in = [r for r in series if r.nav_date <= as_of]
    if not rows_in:
        return Window(period_days, [], None, as_of, "", reasons=["no_observations"])
    start = (date.fromisoformat(as_of) - timedelta(days=period_days)).isoformat()
    window_rows = [r for r in rows_in if r.nav_date > start]
    anchor = None
    anchor_row = None
    for r in rows_in:
        if r.nav_date <= start:
            anchor = r.nav_date
            anchor_row = r
        else:
            break
    w = Window(period_days, window_rows, anchor, as_of, start, anchor_row=anchor_row)
    if not window_rows:
        w.reasons.append("empty_window")
        return w

    # 覆盖率：仅当窗口起点之前没有任何观测（历史不足/长期停牌）时才判缺口；
    # 有边界锚点时由下面的 max_gap 检查负责，避免把交易所长假误判为数据缺口。
    first_date = date.fromisoformat(window_rows[0].nav_date)
    lag = (first_date - date.fromisoformat(start)).days
    gap_limit = max_gap(period_days, max_gap_days)
    if anchor is None and lag > gap_limit:
        w.reasons.append(f"coverage_gap:{lag}d")

    # 最大间隔与采样节奏
    prev = date.fromisoformat(anchor) if anchor else date.fromisoformat(window_rows[0].nav_date)
    worst = 0
    gaps: list[int] = []
    for r in window_rows:
        cur = date.fromisoformat(r.nav_date)
        gaps.append((cur - prev).days)
        worst = max(worst, (cur - prev).days)
        prev = cur
    w.max_gap_days = worst
    if worst > gap_limit:
        w.reasons.append(f"gap_exceeded:{worst}d>{gap_limit}d")

    if gaps:
        ordered = sorted(gaps)
        mid = len(ordered) // 2
        median = float(ordered[mid]) if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2.0
        w.median_gap_days = median
        # p75（最近秩）：混合披露（开放期日更、封闭期周更）的中位数会落在 1 天，
        # 但 p75 仍能反映"每 4 次观测里至少有 1 次间隔 >= N 天"，比中位数稳健。
        idx = max(0, min(len(ordered) - 1, -(-len(ordered) * 3 // 4) - 1))
        w.p75_gap_days = float(ordered[idx])
    w.min_points_used = _effective_min_points(period_days, w.p75_gap_days)
    if w.n < w.min_points_used:
        w.reasons.append(f"insufficient_points:{w.n}<{w.min_points_used}")
    return w


def _effective_min_points(period_days: int, cadence_gap_days: float | None) -> int:
    """日频序列用 80% 交易日；周频/月频/混合披露按自身节奏折算（只放宽不收紧）。"""
    base = min_points(period_days)
    if not cadence_gap_days or cadence_gap_days <= contract.CADENCE_DAILY_MAX_GAP_DAYS:
        return base
    floor = contract.MIN_POINTS_FLOOR_SHORT if period_days <= 7 else contract.MIN_POINTS_FLOOR_DEFAULT
    expected = period_days / cadence_gap_days
    cadence_need = max(floor, -(-int(expected * contract.CADENCE_MIN_POINTS_RATIO * 100) // 100))
    return min(base, cadence_need)


def split_ratio(cur: NavRow, prev: NavRow | None) -> float | None:
    """份额拆分/折算的比例：单位净值与累计净值**同比例**跳变时返回该比例。

    F-46 §6.4：拆分（1 份拆 2 份、份额折算）会让单位净值一夜腰斩，但投资者
    没有亏损：单位净值与累计净值同比例下降，差额 Δacc-Δnav 也不为 0（不能用
    分红判定）。这里用"两个字段的环比相等"作为拆分签名；分红日只有单位净值
    下跌、累计净值不跌，两者比例不同，因此不会被误判。
    """
    if prev is None or not cur.unit_nav or not prev.unit_nav:
        return None
    if not cur.acc_nav or not prev.acc_nav:
        return None
    su = cur.unit_nav / prev.unit_nav
    sa = cur.acc_nav / prev.acc_nav
    if abs(su - sa) <= 1e-6 * max(1.0, abs(sa)):
        return su
    return None


# 常见的份额折算/拆分因子。真实公告的比例几乎总是这些数（或它们的倒数），
# 落在集合外就说明"同比例跳变"更可能是数据修订而不是拆分。
CLEAN_SPLIT_FACTORS = (0.1, 0.2, 0.25, 0.4, 0.5, 1.5, 2.0, 3.0, 4.0, 5.0, 10.0)


def split_kind(ratio: float | None) -> str | None:
    """拆分比例 -> 'clean' / 'unproven' / None（不是拆分）。

    判定顺序：先看比例本身是否接近标准因子，再看其倒数是否接近 1..10 的整数
    （1 拆 3 会给出 0.3333，标准因子表里没有，但倒数 3 是整数）。
    """
    if ratio is None or ratio <= 0:
        return None
    if abs(ratio - 1.0) <= 0.005:
        return None
    for factor in CLEAN_SPLIT_FACTORS:
        if abs(ratio - factor) <= 0.005 * max(1.0, factor):
            return "clean"
    inv = 1.0 / ratio
    for k in range(1, 11):
        if abs(inv - k) <= 0.01 * k:
            return "clean"
    return "unproven"


def split_stats(rows: Sequence[NavRow], anchor: NavRow | None = None
                ) -> tuple[int, int]:
    """窗口内的拆分事件计数 -> (clean, unproven)。只统计相邻观测。

    F-148：比例"不是标准因子"本身不能证明是拆分 —— 结构比例字段（acc=k·unit）
    上任何一次真实大涨都满足"同比例"。这里用证据分类判定：growth 与净值环比
    一致的真实行情不计入拆分；只有缺 growth 或与环比冲突的跳变才算 unproven。
    """
    clean = 0
    unproven = 0
    prev = anchor
    for r in rows:
        if prev is not None:
            sp = split_ratio(r, prev)
            if sp is not None and abs(sp - 1.0) > 0.05:
                ev = evidence.classify_step(
                    prev_date=prev.nav_date, cur_date=r.nav_date,
                    unit_prev=prev.unit_nav, unit_cur=r.unit_nav,
                    acc_prev=prev.acc_nav, acc_cur=r.acc_nav,
                    growth_pct=r.growth_pct, ratio=sp,
                    split_kind=split_kind(sp))
                if ev.decision == evidence.ZERO_SPLIT:
                    clean += 1
                elif ev.decision == evidence.DROP_UNCONFIRMED:
                    unproven += 1
        prev = r
    return clean, unproven

def _reset_evidence(win: "Window") -> None:
    """重置证据计数 —— 每个口径尝试（growth / accum / unit）单独判定。

    resolve_returns 会依次尝试三条路径，某条路径丢弃全部观测后会落到下一条。
    计数必须跟着"最终采用的口径"走，否则同一跳变被三条路径各记一次，
    报告里 unconfirmed_steps 会凭空放大。
    """
    win.unconfirmed_steps = 0
    win.conflict_steps = 0
    win.market_move_rows = 0
    win.split_zero_rows = 0
    win.level_derived_rows = 0
    win.distribution_inferred_rows = 0
    win.distribution_model_rejected = False
    win.evidence_counts = {}
    win.step_evidence = []


def _record_step(win: "Window", ev: "evidence.StepEvidence", prev_date: str,
                 cur_date: str) -> None:
    """累计证据计数；异常步骤（拆分签名/极端跳变/被丢观测）留逐事件证据。"""
    win.evidence_counts[ev.step_class] = win.evidence_counts.get(ev.step_class, 0) + 1
    if ev.decision == evidence.USE_GROWTH:
        win.market_move_rows += 1
    elif ev.decision == evidence.ZERO_SPLIT:
        win.split_zero_rows += 1
    elif ev.decision == evidence.USE_LEVEL:
        win.level_derived_rows += 1
    elif ev.decision == evidence.DROP_UNCONFIRMED:
        win.unconfirmed_steps += 1
        if ev.step_class == evidence.CONFLICT:
            win.conflict_steps += 1
    split_like = ev.ratio is not None and abs(ev.ratio - 1.0) > 0.05
    if split_like or ev.decision == evidence.DROP_UNCONFIRMED:
        win.step_evidence.append({"fcode": None, "prev_date": prev_date,
                                  "nav_date": cur_date, **ev.as_row()})


def reconstruct_return(cur: NavRow, prev: NavRow | None) -> float | None:
    """用净值环比还原一步收益（用于伪零/缺失的 growth_pct）。

    分红日单位净值会因除息下跌，而累计净值不变；当累计净值环比明显高于单位净值环比时，
    说明这一步是分红除息而非真实亏损，取累计净值口径（单步近似等于真实收益）。
    """
    if prev is None or cur is None:
        return None
    if not cur.unit_nav or not prev.unit_nav:
        if cur.acc_nav and prev.acc_nav:
            return cur.acc_nav / prev.acc_nav - 1.0
        return None
    sp = split_ratio(cur, prev)
    if sp is not None and abs(sp - 1.0) > 0.05:
        # 份额拆分/折算：不构成收益，也没有真实亏损。
        # §6.3（Stage 6.10）：只有比例落在标准因子集合里（clean）才记 0 收益；
        # 比例可疑（unproven）说明这可能是数据修订或未知公司行为，经济收益不可确认，
        # 返回 None 让调用方丢弃该区间（进入 dropped_obs），不得构造 0.00% 收益。
        if split_kind(sp) != "clean":
            return None
        return 0.0
    d_nav = cur.unit_nav - prev.unit_nav
    # 分红判定必须看"差额"而不是"比率"：acc = nav + 累计分红，所以正常日的 Δacc == Δnav，
    # 只有除息日 Δacc - Δnav == 每份分红 D。用比率比较会把所有下跌日都误判为分红（首版 bug）。
    if cur.acc_nav is not None and prev.acc_nav is not None:
        d_acc = cur.acc_nav - prev.acc_nav
        if (d_acc - d_nav) > 1e-4:
            return d_acc / prev.unit_nav      # 含分红的真实收益
    return d_nav / prev.unit_nav


def _event_window(events: dict[str, tuple[float, float]], start: str, end: str
                  ) -> tuple[float, float, bool]:
    """归属到 (start, end] 的现金分红与份额倍数。

    除息日几乎不会正好落在观测日上（周更/定开基金尤其），因此按区间归属而不是
    按日精确匹配；否则这些基金的分红会被整段丢掉。
    """
    div, split, hit = 0.0, 1.0, False
    for day, (d, s) in events.items():
        if start < day <= end:
            div += d
            split *= s
            hit = True
    return div, split, hit


def _count_event_returns(rows: Sequence[NavRow], anchor: NavRow | None,
                         events: dict[str, tuple[float, float]]) -> int:
    """真正被事件改写过的收益行数（按"相邻观测区间命中事件"计数）。"""
    if not events:
        return 0
    prev = anchor
    hit = 0
    for r in rows:
        if prev is not None and prev.unit_nav and r.unit_nav:
            if _event_window(events, prev.nav_date, r.nav_date)[2]:
                hit += 1
        prev = r
    return hit


def _return_series(rows: Sequence[NavRow], anchor: NavRow | None = None,
                   events: dict[str, tuple[float, float]] | None = None,
                   win: "Window | None" = None
                   ) -> tuple[list[float], list[str], str | None, int, int]:
    """逐观测的有效收益序列（小数）-> (returns, base_date, 还原行数, 丢弃行数)。

    F-46（Stage 6.8）三条硬规则：

    1) 禁止零补齐。旧实现 (g or 0.0)/100 把"没有日增长率"变成 0.00% 收益，
       缺失越多序列越平滑：波动被压低、下行样本变少、Sharpe/Calmar 被抬高，
       等于"数据质量越差得分越高"。现在还原不出来就丢弃该观测并计数。
    2) 跨缺口用净值水平还原。丢弃一行时不推进 prev，下一次观测按
       reconstruct_return 用净值/累计净值差还原整段收益（多日累计收益），
       而不是拆成若干假的单日收益。
    3) 没有基期就不计收益。首行之前没有任何观测时（无 anchor），该行的
       growth_pct 相对的是窗口外基期，纳入会让收益区间长于可度量的 D；
       丢弃并把它当作后续观测的基期水平。
    """
    out: list[float] = []
    dates: list[str] = []
    prev = anchor
    base = anchor.nav_date if anchor is not None else None
    recon = 0
    dropped = 0
    events = events or {}
    for r in rows:
        g = r.growth_pct
        if events and prev is not None and prev.unit_nav and r.unit_nav:
            div, split, hit = _event_window(events, prev.nav_date, r.nav_date)
            if hit:
                # F-94：已登记事件优先于一切启发式。经济收益 =
                # (拆分后净值 × 份额倍数 + 每份现金分红) / 前收单位净值 − 1。
                out.append((r.unit_nav * split + div) / prev.unit_nav - 1.0)
                dates.append(r.nav_date)
                if base is None:
                    base = prev.nav_date
                prev = r
                continue
        pseudo_zero = False
        if prev is not None and r.unit_nav and prev.unit_nav:
            _sp = split_ratio(r, prev)
            if _sp is not None and abs(_sp - 1.0) > 0.05:
                # F-148：这一步带"单位与累计同比例跳变"的签名。旧实现只要比例不是
                # 标准因子就整段丢弃，把 122/128 条真实行情（growth 与环比一致）
                # 当成未证实拆分。现在按证据分类处理，并让窗口记账。
                ev = evidence.classify_step(
                    prev_date=prev.nav_date, cur_date=r.nav_date,
                    unit_prev=prev.unit_nav, unit_cur=r.unit_nav,
                    acc_prev=prev.acc_nav, acc_cur=r.acc_nav,
                    growth_pct=r.growth_pct, ratio=_sp,
                    split_kind=split_kind(_sp))
                if win is not None:
                    _record_step(win, ev, prev.nav_date, r.nav_date)
                if ev.decision == evidence.USE_GROWTH and g is not None:
                    if base is None:
                        base = prev.nav_date
                    out.append(g / 100.0)
                    dates.append(r.nav_date)
                    prev = r
                    continue
                if ev.decision == evidence.ZERO_SPLIT:
                    if base is None:
                        base = prev.nav_date
                    out.append(0.0)
                    dates.append(r.nav_date)
                    prev = r
                    continue
                if ev.decision == evidence.USE_LEVEL and prev.unit_nav:
                    # 供应商 growth 缺失或恒为 0，但单位净值确实在动：按净值环比
                    # 还原这一步的价格收益，标 DERIVED_LEVEL（非独立证据）。
                    if base is None:
                        base = prev.nav_date
                    out.append(r.unit_nav / prev.unit_nav - 1.0)
                    dates.append(r.nav_date)
                    prev = r
                    continue
                # CONFLICT / INSUFFICIENT：经济收益无法确认。丢弃该观测但推进 prev，
                # 避免把可疑跳变记成 0% 或让后续观测跨缺口重算。
                dropped += 1
                prev = r
                continue
        if g is not None and abs(g) < 1e-12 and prev is not None and r.unit_nav and prev.unit_nav:
            # growth==0 且净值变了 = 伪零（周更基金在非披露日返回 0），但**拆分日例外**：
            # 拆分时供应商给的 0.00% 是对的，净值腰斩不是亏损。split_ratio 用"单位与累计
            # 同比例跳变"识别拆分，避免把 1 拆 2 记成 -50%。
            sp = split_ratio(r, prev)
            is_split = sp is not None and abs(sp - 1.0) > 0.05
            pseudo_zero = (not is_split) and abs(r.unit_nav / prev.unit_nav - 1.0) > 1e-6
        if g is None or pseudo_zero:
            rec = reconstruct_return(r, prev)
            if rec is None:
                dropped += 1
                if prev is None:
                    prev = r          # 保留净值水平，供下一次观测跨缺口还原
                continue
            if base is None and prev is not None:
                base = prev.nav_date
            out.append(rec)
            dates.append(r.nav_date)
            recon += 1
            prev = r
            continue
        if prev is None:
            dropped += 1
            prev = r
            continue
        if base is None:
            base = prev.nav_date      # 首个可度量收益的基期
        out.append(g / 100.0)
        dates.append(r.nav_date)
        prev = r
    return out, dates, base, recon, dropped


def _is_constant_acc_scale(prev: NavRow, cur: NavRow) -> bool:
    """acc = k·unit（k≠1）的结构性比例：不能用 Δacc−Δnav 当分红。"""
    if not (prev.unit_nav and cur.unit_nav and prev.acc_nav and cur.acc_nav):
        return False
    kp = prev.acc_nav / prev.unit_nav
    kc = cur.acc_nav / cur.unit_nav
    if abs(kp - 1.0) < 0.01 or abs(kc - 1.0) < 0.01:
        return False
    return abs(kc - kp) <= max(1e-4, 1e-4 * abs(kp))


def _return_series_precise(rows: Sequence[NavRow], anchor: NavRow | None = None,
                           events: dict[str, tuple[float, float]] | None = None,
                           win: "Window | None" = None
                           ) -> tuple[list[float], list[str], str | None, int, int]:
    """2026.12.3 高精度路径：连续日以单位净值环比为准，事件/累计差额仅用于复权。

    供应 growth_pct 只有两位百分数，240 次复利会把舍入噪声滚成 10–20bp 年收益
    偏差。普通交易日直接用 4 位单位净值相除；有登记事件用事件式；未登记分配由
    Δacc−Δnav 推得（单独计数并降证据等级）；结构性 acc=k·unit 不当作分红。
    """
    out: list[float] = []
    dates: list[str] = []
    prev = anchor
    base = anchor.nav_date if anchor is not None else None
    recon = 0
    dropped = 0
    events = events or {}

    # 2026.12.5：用“累计分配阶梯性”验证加法累计净值模型是否适用于本窗口。
    # 真实分红基金 acc = unit + 累计分红，差额 d = acc − unit 在非除息日保持不变、
    # 只在除息日阶梯式上升；部分 LOF/特殊复权基金的 acc 不满足加法模型，d 几乎每天
    # 漂移（Δacc−Δunit 会产生上百次伪分红）。
    # 旧版用 candidates 对比 `steps`，而 steps 排除了 _is_constant_acc_scale 判为比例
    # 恒定的步：真实分红基金累计分红累积后 acc/unit 比例缓慢变化，大量非除息日被误判为
    # 恒定比例，steps 只剩几十步，真实分红（17 次/1212 步）也超过 max(3, 5%·steps) 被
    # 整窗拒绝（010803/472007/008875 长周期收益偏差 15–74bp）。现在改为：
    #   1) 只对非结构性缩放报价的窗口做检测（中位 acc/unit 落在 [0.2, 5]）；
    #   2) 统计所有相邻观测里 d 发生漂移的步数占比，而不是被过滤后的分母。
    # 真实分红基金漂移占比 <2%；伪分配基金 >75%。阈值 25% 且至少 6 步。
    _ratios = sorted(
        r.acc_nav / r.unit_nav for r in rows
        if r.unit_nav and r.unit_nav > 0 and r.acc_nav is not None and r.acc_nav > 0)
    _med_ratio = _ratios[len(_ratios) // 2] if _ratios else None
    if _med_ratio is not None and 0.2 <= _med_ratio <= 5.0:
        steps = 0
        drift = 0
        _scan_prev = anchor
        for _r in rows:
            if _scan_prev is not None and _scan_prev.unit_nav and _r.unit_nav \
                    and _r.acc_nav is not None and _scan_prev.acc_nav is not None:
                steps += 1
                _d_prev = _scan_prev.acc_nav - _scan_prev.unit_nav
                _d_cur = _r.acc_nav - _r.unit_nav
                if abs(_d_cur - _d_prev) > 1e-4:
                    drift += 1
            _scan_prev = _r
        if steps >= 20 and drift > max(5, int(steps * 0.25)):
            if win is not None:
                win.distribution_model_rejected = True
            out, dates, base, recon, dropped = _return_series(rows, anchor, events, win)
            return out, dates, base, recon, dropped

    # 2026.12.6：两处增量修正 ——
    # (a) 孤立“累计分配尖峰”观测：d = acc − unit 相对前后两侧都突变且近似完全回冲
    #     （006934 2022-01-16 周日、009284 2024-02-25 周日的脏行）。旧口径把它当一次
    #     正分配、下一行反向跳变按净值比计入，生成 +3% 类高估；剔除该观测后跨缺口用
    #     单位净值/事件还原。
    # (b) 剔除尖峰后 d 仍出现下降（加法累计分配模型下不可能）：模型不成立，整窗拒绝
    #     并退回 growth（如 000465 定期支付份额折算序列，旧口径 5 年推断 178 次分配）。
    _spikes: set[int] = set()
    _ds: list[float | None] = [
        (r.acc_nav - r.unit_nav) if (r.unit_nav and r.acc_nav is not None) else None
        for r in rows]
    if _med_ratio is not None and 0.2 <= _med_ratio <= 5.0:
        if len(rows) >= 3:
            for _i in range(1, len(rows) - 1):
                if _ds[_i] is None or _ds[_i - 1] is None or _ds[_i + 1] is None:
                    continue
                _up = _ds[_i] - _ds[_i - 1]
                _dn = _ds[_i] - _ds[_i + 1]
                if abs(_up) > 1e-4 and abs(_dn) > 1e-4 and _up * _dn > 0:
                    if abs(_up - _dn) <= max(1e-3, 0.25 * max(abs(_up), abs(_dn))):
                        _spikes.add(_i)
        _neg = 0
        _last_d = None
        for _i in range(len(rows)):
            if _i in _spikes:
                continue
            if _ds[_i] is not None:
                if _last_d is not None and _ds[_i] - _last_d < -1e-4:
                    _neg += 1
                _last_d = _ds[_i]
        if _neg > 0:
            if win is not None:
                win.distribution_model_rejected = True
            out, dates, base, recon, dropped = _return_series(rows, anchor, events, win)
            return out, dates, base, recon, dropped

    for _idx, r in enumerate(rows):
        if _idx in _spikes:
            continue
        if prev is None or not prev.unit_nav or prev.unit_nav <= 0 or r.unit_nav is None or r.unit_nav <= 0:
            dropped += 1
            if r.unit_nav is not None and r.unit_nav > 0:
                prev = r
            continue
        div, split, hit = _event_window(events, prev.nav_date, r.nav_date)
        if hit:
            ret = (r.unit_nav * split + div) / prev.unit_nav - 1.0
            if win is not None:
                _record_step(win, evidence.classify_step(
                    prev_date=prev.nav_date, cur_date=r.nav_date,
                    unit_prev=prev.unit_nav, unit_cur=r.unit_nav,
                    acc_prev=prev.acc_nav, acc_cur=r.acc_nav,
                    growth_pct=r.growth_pct, ratio=split_ratio(r, prev), split_kind=None,
                    has_event=True), prev.nav_date, r.nav_date)
            if base is None:
                base = prev.nav_date
            out.append(ret)
            dates.append(r.nav_date)
            prev = r
            continue
        _sp = split_ratio(r, prev)
        if _sp is not None and abs(_sp - 1.0) > 0.05:
            ev = evidence.classify_step(
                prev_date=prev.nav_date, cur_date=r.nav_date,
                unit_prev=prev.unit_nav, unit_cur=r.unit_nav,
                acc_prev=prev.acc_nav, acc_cur=r.acc_nav,
                growth_pct=r.growth_pct, ratio=_sp, split_kind=split_kind(_sp))
            if win is not None:
                _record_step(win, ev, prev.nav_date, r.nav_date)
            if ev.decision in (evidence.USE_GROWTH, evidence.USE_LEVEL):
                # 真实行情（包括结构性 k 倍 acc 的普通上涨），按单位净值环比。
                if base is None:
                    base = prev.nav_date
                out.append(r.unit_nav / prev.unit_nav - 1.0)
                dates.append(r.nav_date)
                prev = r
                continue
            if ev.decision == evidence.ZERO_SPLIT:
                if base is None:
                    base = prev.nav_date
                out.append(0.0)
                dates.append(r.nav_date)
                prev = r
                continue
            dropped += 1
            prev = r
            continue

        # 无拆分签名、无登记事件：连续日采用高精度单位净值环比。
        if (r.acc_nav is not None and prev.acc_nav is not None
                and not _is_constant_acc_scale(prev, r)):
            d_acc = r.acc_nav - prev.acc_nav
            d_nav = r.unit_nav - prev.unit_nav
            if d_acc - d_nav > 1e-4:
                if abs(d_acc) <= 0.5 * prev.unit_nav:
                    if base is None:
                        base = prev.nav_date
                    # 总收益率 = (unit_cur + 隐含分配 − unit_prev) / unit_prev
                    #           = (acc_cur − acc_prev) / unit_prev
                    # d_acc 可正可负（市场下跌+分红可同时发生），必须保留其符号。
                    out.append(d_acc / prev.unit_nav)
                    dates.append(r.nav_date)
                    if win is not None:
                        win.distribution_inferred_rows += 1
                    prev = r
                    continue
                # acc 序列自相矛盾：退回价格路径并留痕，绝不把异常当分红。
                if win is not None:
                    win.distribution_inferred_rows += 1
        if base is None:
            base = prev.nav_date
        out.append(r.unit_nav / prev.unit_nav - 1.0)
        dates.append(r.nav_date)
        prev = r
    return out, dates, base, recon, dropped


def effective_returns(rows: Sequence[NavRow], anchor: NavRow | None = None,
                      events: dict[str, tuple[float, float]] | None = None,
                      *, precision: bool = False
                      ) -> tuple[list[float], int]:
    """逐观测的有效收益序列（小数），返回 (returns, 还原行数)。语义见 _return_series。"""
    out, _dates, _base, recon, _dropped = (_return_series_precise(rows, anchor, events)
                                             if precision else _return_series(rows, anchor, events))
    return out, recon


def effective_series(rows: Sequence[NavRow], anchor: NavRow | None = None,
                     events: dict[str, tuple[float, float]] | None = None,
                     *, precision: bool = False
                     ) -> tuple[list[str], list[float], int]:
    """与 effective_returns 同口径，但额外返回每笔收益的观测日 -> (dates, returns, recon)。

    需要"按日期"而不是"按下标"对齐观测的调用方（尾部指标的自然月/滚动窗口）用这个。
    """
    out, dates, _base, recon, _dropped = (_return_series_precise(rows, anchor, events)
                                            if precision else _return_series(rows, anchor, events))
    return dates, out, recon


# F-46 §6.5：收益口径的证据等级。价格代理（单位净值差）不含分红与拆分，
# 不能与总收益序列混进同一分位母体，只能作观察口径。
BASIS_QUALITY = {
    "unit_nav_total_return": "primary",
    "daily_growth_pct": "primary",
    "accum_proxy": "proxy_accum",
    "price_return_proxy": "proxy_price",
    "none": "none",
}


def basis_quality(basis: str) -> str:
    """收益口径 -> 证据等级（primary / proxy_accum / proxy_price / none）。"""
    return BASIS_QUALITY.get(basis, "none")


def resolve_returns(window: Window, anchor: NavRow | None = None,
                    events: dict[str, tuple[float, float]] | None = None,
                    *, precision: bool = False
                    ) -> tuple[list[float], str, int]:
    """按 daily_growth_pct > accum_nav > unit_nav 的优先级还原日收益序列。

    返回 (returns, basis, proxy_rows)。basis 记录实际使用的口径。
    伪零修正：定开债基等周频披露的基金，上游 equityReturn 在非连续披露日返回 0，
    直接链式会把真实波动抹平（ADR-051）。此处检测 growth==0 但净值变动 >1e-6 的行，
    改用净值环比还原，并把行数记在 window.reconstructed_rows。
    """
    if not window.rows:
        return [], "none", 0
    # 拆分证据与口径无关（daily_growth_pct / acc / unit 三条路径都要报），
    # 在这里统一记一次，engine 会把它写进 undefined_reasons。
    window.split_events, window.split_unproven = split_stats(
        window.rows, anchor or window.anchor_row)
    growth_ok = sum(1 for r in window.rows if r.growth_pct is not None)
    _reset_evidence(window)
    if events:
        window.events_applied = len({d for d in events
                                     if window.rows and d <= window.rows[-1].nav_date
                                     and d > (anchor.nav_date if anchor else window.rows[0].nav_date)})
        window.events_orphan = max(0, len(events) - window.events_applied)
    if precision:
        _reset_evidence(window)
        returns, dates, base, recon, dropped = _return_series_precise(
            window.rows, anchor or window.anchor_row, events, window)
        if events:
            window.event_returns = _count_event_returns(window.rows,
                                                        anchor or window.anchor_row, events)
        window.reconstructed_rows = recon
        window.base_date = base
        window.dropped_obs = dropped
        window.return_dates = dates
        window.events_applied = len({d for d in (events or {})
                                     if window.rows and d <= window.rows[-1].nav_date
                                     and d > (anchor.nav_date if anchor else window.rows[0].nav_date)})
        window.events_orphan = max(0, len(events or {}) - window.events_applied)
        if returns:
            return returns, ("daily_growth_pct" if window.distribution_model_rejected
                             else "unit_nav_total_return"), 0

    if growth_ok >= max(1, int(len(window.rows) * 0.9)):
        _reset_evidence(window)
        returns, dates, base, recon, dropped = _return_series(
            window.rows, anchor or window.anchor_row, events, window)
        if events:
            window.event_returns = _count_event_returns(window.rows,
                                                        anchor or window.anchor_row, events)
        window.reconstructed_rows = recon
        window.base_date = base
        window.dropped_obs = dropped
        window.return_dates = dates
        if returns:
            return returns, "daily_growth_pct", 0

    # accum_nav 代理：用累计净值差分（含分红，但不含分红再投资复利，属代理口径）
    acc_ok = sum(1 for r in window.rows if r.acc_nav)
    if acc_ok >= max(2, int(len(window.rows) * 0.9)):
        _reset_evidence(window)
        returns = _diff_returns(window, "acc_nav", events)
        if returns:
            window.event_returns = max(window.event_returns,
                                       _count_event_returns(window.rows,
                                                            anchor or window.anchor_row, events or {}))
            return returns, "accum_proxy", len(returns)
    _reset_evidence(window)
    returns = _diff_returns(window, "unit_nav", events)
    if returns:
        window.event_returns = max(window.event_returns,
                                   _count_event_returns(window.rows,
                                                        anchor or window.anchor_row, events or {}))
        return returns, "price_return_proxy", len(returns)
    return [], "none", 0


def _diff_returns(window: Window, field_name: str,
                  events: dict[str, tuple[float, float]] | None = None) -> list[float]:
    """净值差收益。F-46：缺失行不补 0，跨缺口按水平差还原整段收益。

    旧实现把"缺行"与"上一值为 0"都记成 0.00% 收益，导致稀疏披露基金的
    波动被系统性抹平、回撤被低估。
    """
    out: list[float] = []
    dates: list[str] = []
    prev: float | None = None
    prev_row: NavRow | None = None
    base: str | None = None
    dropped = 0
    for r in window.rows:
        cur = getattr(r, field_name)
        if not cur or cur <= 0:
            dropped += 1
            continue
        if prev is None:
            prev = cur
            prev_row = r
            base = r.nav_date
            continue
        if events and field_name == "unit_nav" and r.unit_nav and prev_row and prev_row.unit_nav:
            # F-94：净值差路径同样先看真实事件，否则"没有 growth_pct"的基金
            # （大量纯债/定开基金）永远拿不到事件证据。
            div, split, hit = _event_window(events, prev_row.nav_date, r.nav_date)
            if hit:
                out.append((r.unit_nav * split + div) / prev_row.unit_nav - 1.0)
                dates.append(r.nav_date)
                prev = cur
                prev_row = r
                continue
        sp = split_ratio(r, prev_row)
        if sp is not None and abs(sp - 1.0) > 0.05:
            # F-148：净值差路径同样按证据分类，真实行情不再被当成拆分记 0。
            ev = evidence.classify_step(
                prev_date=prev_row.nav_date, cur_date=r.nav_date,
                unit_prev=prev_row.unit_nav, unit_cur=r.unit_nav,
                acc_prev=prev_row.acc_nav, acc_cur=r.acc_nav,
                growth_pct=r.growth_pct, ratio=sp, split_kind=split_kind(sp))
            _record_step(window, ev, prev_row.nav_date, r.nav_date)
            if ev.decision == evidence.DROP_UNCONFIRMED:
                dropped += 1
                prev = cur
                prev_row = r
                continue
            if ev.decision in (evidence.USE_GROWTH, evidence.USE_LEVEL):
                out.append(cur / prev - 1.0)
            else:
                out.append(0.0)   # 拆分/折算/单位切换：差价为 0 收益，不能记成 -50%
        else:
            out.append(cur / prev - 1.0)
        dates.append(r.nav_date)
        prev = cur
        prev_row = r
    window.base_date = base
    window.dropped_obs = max(window.dropped_obs, dropped)
    window.return_dates = dates
    return out
