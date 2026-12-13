"""费率适用性模型（F-121 / F-122，D-121）。

为什么需要这个模块
------------------
生产把费率当成"一个百分比"：fund_profile.max_sub_fee_pct / max_red_fee_pct 取的是
阶梯里的最大值，fund_fee_meta.redemption_1y_pct / redemption_3y_pct 只是两个快照点。
合同里的费率实际是四元组：

    (fee_kind, 份额类别, 持有期/金额档位, 生效时点)

- fee_kind：申购 purchase / 赎回 redeem / 管理 manage / 托管 custody /
  销售服务 service / 销售 sales（生产无对应列 → 明确 unavailable）；
- 持有期分档：redemption 的 days_lo..days_hi 在生产里是**闭区间**（8,559 只、20,031 档）；
- 份额类别：A/C/E/I 的管理费、销售服务费不同，同一批 tier 行也可能只属于某一类；
- 生效时点：observed_at 只是抓取时间，不等于合同生效时间。

本模块只回答一件事："给定基金 + 份额 + 持有天数 + 金额，这一档费率是多少；
说不清时，说不清在哪一类。"它不写库、不改指标公式、不放宽筛选。

unknown 语义（硬约束）
--------------------
"查不到"绝不折叠成 0%。下列状态一律返回 state=unknown 并带原因码：

- no_term             没有任何该 fee_kind 的条款行
- not_day_addressable 赎回档缺 days_lo/days_hi（生产 2,211 行），无法按天定位
- no_band_covers      有档位但没有一档覆盖该天数（档位缺口）
- band_ambiguous      多档同时覆盖且费率不同
- rate_missing        rate_pct 为空且不是固定费
- amount_required     申购档按金额分档但未给金额
- share_class_required 所有候选都限定了份额类别但调用方未给
- not_yet_effective / expired  生效时点不在有效期内

rate_pct 为空但 fixed_cny 非空（生产 purchase 4,727 行）时返回 basis=fixed_cny：
费用是已知的固定金额，不是 0%，也不是百分比。
"""
from __future__ import annotations

import sqlite3

from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

FEE_KINDS: tuple[str, ...] = (
    "purchase",   # 申购（含认购 subscription，用 stage 区分）
    "redeem",     # 赎回
    "manage",     # 管理费
    "custody",    # 托管费
    "service",    # 销售服务费（C/E/I 类）
    "sales",      # 销售费（前端一次性）；生产无此列 → unavailable
)
ANNUAL_KINDS: tuple[str, ...] = ("manage", "custody", "service", "sales")
ONE_OFF_KINDS: tuple[str, ...] = ("purchase", "redeem")
CONFIDENCE_ORDER: tuple[str, ...] = ("confirmed", "derived", "inferred", "unknown")

STATE_KNOWN = "known"
STATE_UNKNOWN = "unknown"

BASIS_RATE = "rate_pct"
BASIS_FIXED = "fixed_cny"

REASON_NO_TERM = "no_term"
REASON_NOT_DAY_ADDRESSABLE = "not_day_addressable"
REASON_NO_BAND_COVERS = "no_band_covers"
REASON_BAND_AMBIGUOUS = "band_ambiguous"
REASON_RATE_MISSING = "rate_missing"
REASON_AMOUNT_REQUIRED = "amount_required"
REASON_CLASS_REQUIRED = "share_class_required"
REASON_NOT_YET_EFFECTIVE = "not_yet_effective"
REASON_EXPIRED = "expired"
REASON_REDUNDANT_BAND = "band_redundant_same_rate"
REASON_UNAVAILABLE = "unavailable"
REASON_FIXED_FEE = "fixed_fee_only"
REASON_STAGE_AMBIGUOUS = "stage_ambiguous"
REASON_STAGE_ABSENT = "stage_absent"


def _as_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True)
class Band:
    """一个轴向区间。days 用闭/半开表达，cny 的 hi 按生产口径为开区间。"""

    lo: float | None = None
    hi: float | None = None
    lo_closed: bool = True
    hi_closed: bool = True
    unit: str = "days"

    def contains(self, value: float) -> bool:
        if self.lo is not None:
            if value < self.lo:
                return False
            if value == self.lo and not self.lo_closed:
                return False
        if self.hi is not None:
            if value > self.hi:
                return False
            if value == self.hi and not self.hi_closed:
                return False
        return True

    @property
    def unbounded(self) -> bool:
        return self.lo is None and self.hi is None

    def label(self) -> str:
        left = "-inf" if self.lo is None else _fmt(self.lo)
        right = "+inf" if self.hi is None else _fmt(self.hi)
        lid = "[" if self.lo_closed else "("
        rid = "]" if self.hi_closed else ")"
        return "%s%s, %s%s" % (lid, left, right, rid)

    def to_json(self) -> dict[str, Any]:
        return {"lo": self.lo, "hi": self.hi, "lo_closed": self.lo_closed,
                "hi_closed": self.hi_closed, "unit": self.unit, "label": self.label()}


def _fmt(value: float) -> str:
    return ("%g" % value) if float(value).is_integer() else ("%.4f" % value).rstrip("0").rstrip(".")


def band_from_legacy_days(days_lo: Any, days_hi: Any) -> Band | None:
    """生产 days_lo/days_hi → 显式 Band（保留闭区间语义）。

    (None, None) 返回 None：这一行没有天数维度，不能声称"覆盖任意持有期"，
    必须交给 resolve 标 not_day_addressable（生产 2,211 行属于此类）。
    """
    lo = _as_float(days_lo)
    hi = _as_float(days_hi)
    if lo is None and hi is None:
        return None
    lo = 0.0 if lo is None else lo
    if lo < 0:
        raise ValueError("band_lo_negative")
    if hi is not None and hi < lo:
        raise ValueError("band_hi_below_lo")
    return Band(lo=lo, hi=hi, lo_closed=True, hi_closed=hi is not None, unit="days")


def amount_band_from_row(amount_lo_cny: Any, amount_hi_cny: Any) -> Band | None:
    """申购金额档：与 fundana/fees/model.py 的 _in_amount 一致（hi 开区间）。"""
    lo = _as_float(amount_lo_cny)
    hi = _as_float(amount_hi_cny)
    if lo is None and hi is None:
        return None
    lo = 0.0 if lo is None else lo
    if hi is not None and hi < lo:
        raise ValueError("amount_hi_below_lo")
    return Band(lo=lo, hi=hi, lo_closed=True, hi_closed=False, unit="cny")


def overlaps(a: Band, b: Band) -> bool:
    if a.unit != b.unit:
        raise ValueError("band_unit_mismatch")
    lo = max(a.lo if a.lo is not None else float("-inf"),
             b.lo if b.lo is not None else float("-inf"))
    if lo == float("-inf"):
        return True
    return a.contains(lo) and b.contains(lo)


def intersection(a: Band, b: Band) -> Band | None:
    if not overlaps(a, b):
        return None
    lo = max(a.lo if a.lo is not None else float("-inf"),
             b.lo if b.lo is not None else float("-inf"))
    hi = min(a.hi if a.hi is not None else float("inf"),
             b.hi if b.hi is not None else float("inf"))
    lo_value = None if lo == float("-inf") else lo
    hi_value = None if hi == float("inf") else hi
    lo_closed = lo_value is None or _left_inclusive(a, lo_value) and _left_inclusive(b, lo_value)
    hi_closed = hi_value is None or _right_inclusive(a, hi_value) and _right_inclusive(b, hi_value)
    return Band(lo=lo_value, hi=hi_value, lo_closed=lo_closed, hi_closed=hi_closed, unit=a.unit)


def _left_inclusive(band: Band, point: float) -> bool:
    if band.lo is None:
        return True
    return band.lo < point or band.lo_closed


def _right_inclusive(band: Band, point: float) -> bool:
    if band.hi is None:
        return True
    return band.hi > point or band.hi_closed


def gaps(bands: Sequence[Band], *, lower: float = 0.0) -> list[Band]:
    """档位缺口（按 lower..+inf 覆盖情况）。空列表=从 lower 起连续覆盖。

    None 下界视为 lower；这样 (None, 6) 与 (7, None) 相邻，不产生假缺口。
    完全没有档位时返回 []（那是"无档位"状态，不是"缺口"，由 diagnose.n_bands=0 区分）。
    """
    if not bands:
        return []
    unit = bands[0].unit
    ordered = sorted(bands, key=lambda b: (b.lo if b.lo is not None else lower,
                                           b.hi if b.hi is not None else float("inf")))
    if unit == "days":
        # 持有期是天数（整数）：[0,6] 与 [7,29] 严丝合缝，不能按浮点报 6–7 的假缺口。
        spans: list[list[Any]] = []
        for band in ordered:
            lo = int(round(band.lo if band.lo is not None else lower))
            hi = None if band.hi is None else int(round(band.hi))
            if spans and (spans[-1][1] is None or lo <= spans[-1][1] + 1):
                last = spans[-1]
                if last[1] is None:
                    continue
                if hi is None or hi > last[1]:
                    last[1] = hi
            else:
                spans.append([lo, hi])
        out: list[Band] = []
        cursor = int(round(lower))
        for lo, hi in spans:
            if lo > cursor:
                out.append(Band(float(cursor), float(lo), True, False, "days"))
            if hi is None:
                return out
            cursor = max(cursor, hi + 1)
        out.append(Band(float(cursor), None, True, False, "days"))
        return out

    out = []
    cursor = lower
    cursor_closed = True
    for band in ordered:
        lo = band.lo if band.lo is not None else lower
        if lo > cursor or (lo == cursor and not (cursor_closed and band.lo_closed)):
            out.append(Band(cursor, lo, cursor_closed, not band.lo_closed, unit))
        if band.hi is None:
            return out
        if band.hi > cursor or (band.hi == cursor and band.hi_closed and cursor_closed):
            cursor = band.hi
            cursor_closed = band.hi_closed
    out.append(Band(cursor, None, not cursor_closed if cursor else True, False, unit))
    return out


def diagnose(bands: Sequence[Band]) -> dict[str, Any]:
    """档位表体检：缺口、重叠、是否覆盖 0 与无上界。"""
    located = [b for b in bands if b is not None]
    overlaps_found: list[dict[str, Any]] = []
    for i in range(len(located)):
        for j in range(i + 1, len(located)):
            if overlaps(located[i], located[j]):
                overlaps_found.append({"a": located[i].label(), "b": located[j].label()})
    glist = gaps(located)
    return {
        "n_bands": len(located),
        "gaps": [g.label() for g in glist],
        "gap_count": len(glist),
        # 0 起点就缺档（例如只有 (7,None) 一档）：持有不足 7 天的费率无从定位
        "gap_from_zero": bool(glist) and (glist[0].lo or 0) == 0,
        "interior_gap_count": sum(1 for g in glist if (g.lo or 0) > 0),
        # 档表在某一侧收尾而没有 (x,None) 档：更久持有期的费率无从定位
        "tail_gap": bool(glist) and glist[-1].hi is None,
        "overlaps": overlaps_found,
        "overlap_count": len(overlaps_found),
        "covers_zero": any(b.contains(0.0) for b in located),
        "has_unbounded": any(b.hi is None for b in located),
    }


@dataclass(frozen=True)
class FeeTerm:
    """一条费率条款。confidence 不是装饰：unknown 的条款不能当事实用。"""

    fcode: str
    fee_kind: str
    rate_pct: float | None = None
    day_band: Band | None = None
    amount_band: Band | None = None
    share_class: str | None = None
    source: str | None = None
    available_at: str | None = None
    effective_from: str | None = None
    effective_to: str | None = None
    confidence: str = "unknown"
    fixed_cny: float | None = None
    discount_pct: float | None = None
    stage: str | None = None          # purchase 时的认购/申购区分（purchase/subscription）
    tier_no: int | None = None
    raw: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.fee_kind not in FEE_KINDS:
            raise ValueError("unknown_fee_kind:%s" % self.fee_kind)
        if self.confidence not in CONFIDENCE_ORDER:
            raise ValueError("unknown_confidence:%s" % self.confidence)
        if self.rate_pct is not None and self.rate_pct < 0:
            raise ValueError("negative_rate")
        if self.fixed_cny is not None and self.fixed_cny < 0:
            raise ValueError("negative_fixed_fee")

    def to_json(self) -> dict[str, Any]:
        return {
            "fcode": self.fcode,
            "fee_kind": self.fee_kind,
            "rate_pct": self.rate_pct,
            "fixed_cny": self.fixed_cny,
            "discount_pct": self.discount_pct,
            "day_band": self.day_band.to_json() if self.day_band else None,
            "amount_band": self.amount_band.to_json() if self.amount_band else None,
            "share_class": self.share_class,
            "source": self.source,
            "available_at": self.available_at,
            "effective_from": self.effective_from,
            "effective_to": self.effective_to,
            "confidence": self.confidence,
            "stage": self.stage,
            "tier_no": self.tier_no,
        }


@dataclass
class Resolution:
    """一次定位的结果。rate_pct=None 时，未知性由 reasons 说明，不是 0。"""

    fcode: str
    fee_kind: str
    state: str = STATE_UNKNOWN
    basis: str = "none"
    rate_pct: float | None = None
    fixed_cny: float | None = None
    unit: str = "one_off"
    day_band: Band | None = None
    amount_band: Band | None = None
    share_class: str | None = None
    confidence: str = "unknown"
    reasons: list[str] = field(default_factory=list)
    candidates: list[dict[str, Any]] = field(default_factory=list)

    @property
    def known(self) -> bool:
        return self.state == STATE_KNOWN

    def as_dict(self) -> dict[str, Any]:
        return {
            "fcode": self.fcode,
            "fee_kind": self.fee_kind,
            "state": self.state,
            "basis": self.basis,
            "rate_pct": self.rate_pct,
            "fixed_cny": self.fixed_cny,
            "unit": self.unit,
            "day_band": self.day_band.to_json() if self.day_band else None,
            "amount_band": self.amount_band.to_json() if self.amount_band else None,
            "share_class": self.share_class,
            "confidence": self.confidence,
            "reasons": list(self.reasons),
            "candidates": list(self.candidates),
        }


def min_confidence(*levels: str) -> str:
    worst = "confirmed"
    for level in levels:
        if level not in CONFIDENCE_ORDER:
            return "unknown"
        if CONFIDENCE_ORDER.index(level) > CONFIDENCE_ORDER.index(worst):
            worst = level
    return worst


def _class_applicable(term: FeeTerm, share_class: str | None) -> bool:
    if term.share_class is None:
        return True
    return share_class is not None and term.share_class == share_class


def _effective(term: FeeTerm, as_of: str | None) -> str | None:
    """返回不符合的原因码；None 表示有效（或无法判断，按有效处理但 confidence 已标）。"""
    if not as_of:
        return None
    if term.effective_from and as_of < term.effective_from:
        return REASON_NOT_YET_EFFECTIVE
    if term.effective_to and as_of > term.effective_to:
        return REASON_EXPIRED
    return None


def _candidate(term: FeeTerm) -> dict[str, Any]:
    return {"tier_no": term.tier_no, "rate_pct": term.rate_pct,
            "fixed_cny": term.fixed_cny, "stage": term.stage,
            "share_class": term.share_class, "confidence": term.confidence,
            "band": term.day_band.label() if term.day_band else None}


def resolve_rate(terms: Iterable[FeeTerm], fee_kind: str, *,
                 holding_days: int | None = None,
                 amount_cny: float | None = None,
                 share_class: str | None = None,
                 stage: str | None = None,
                 as_of: str | None = None) -> Resolution:
    """定位一条费率的取值；说不清就返回 unknown + 原因码。"""
    if fee_kind not in FEE_KINDS:
        raise ValueError("unknown_fee_kind:%s" % fee_kind)
    all_terms = list(terms)
    fc = all_terms[0].fcode if all_terms else ""
    res = Resolution(fcode=fc, fee_kind=fee_kind,
                     unit="annual" if fee_kind in ANNUAL_KINDS else "one_off",
                     share_class=share_class)

    candidates = [t for t in all_terms if t.fee_kind == fee_kind]
    if fee_kind == "purchase":
        # 认购(purchase) 与申购(subscription) 是两笔不同交易，同一只基金的金额档
        # 与费率常不一致（生产 2,793 例）。未指明 stage 时两套费率不同就返回
        # unknown，不拿其中一套冒充另一套；stage 过滤只对 purchase 生效，
        # 避免把 redemption 行一起滤掉。
        if stage is not None:
            staged = [t for t in candidates if t.stage == stage]
            staged += [t for t in candidates if t.stage is None]
            if not staged and candidates:
                # 只有另一套 stage 的档（例如只有认购档）：不能拿认购费当申购费
                res.reasons.append(REASON_STAGE_ABSENT)
                res.candidates = [_candidate(t) for t in candidates]
                return res
            candidates = staged
        else:
            conflict = _stage_conflict(candidates)
            if conflict:
                res.reasons.append(REASON_STAGE_AMBIGUOUS)
                res.candidates = [_candidate(t) for t in candidates]
                return res
    expired = [t for t in candidates if _effective(t, as_of)]
    if expired:
        res.reasons.extend(sorted({code for code in (_effective(t, as_of) for t in expired) if code}))
    candidates = [t for t in candidates if not _effective(t, as_of)]

    if not candidates:
        res.reasons.append(REASON_NO_TERM)
        return res

    if fee_kind in ANNUAL_KINDS:
        return _resolve_annual(res, candidates, share_class)

    class_scoped = [t for t in candidates if t.share_class is not None]
    applicable = [t for t in candidates if _class_applicable(t, share_class)]
    if not applicable:
        res.reasons.append(REASON_CLASS_REQUIRED)
        res.candidates = [_candidate(t) for t in class_scoped]
        return res
    if share_class is None and class_scoped:
        res.reasons.append("share_class_not_specified")

    if fee_kind == "redeem":
        return _resolve_by_days(res, applicable, holding_days)
    return _resolve_by_amount(res, applicable, amount_cny)


PURCHASE_STAGES = ("purchase", "subscription")


def _stage_conflict(candidates: Sequence[FeeTerm]) -> dict[str, set]:
    """认购/申购两套 stage 的费率是否不一致；返回 {stage: {(rate, fixed)}} 供取证。

    只比较费率与固定费；金额档差异本身不构成歧义（同一费率可挂不同档）。
    """
    by_stage: dict[str, set] = {}
    for t in candidates:
        if t.stage not in PURCHASE_STAGES:
            continue
        key = (round(t.rate_pct, 10) if t.rate_pct is not None else None, t.fixed_cny)
        by_stage.setdefault(t.stage, set()).add(key)
    if len(by_stage) < 2:
        return {}
    groups = list(by_stage.values())
    if all(g == groups[0] for g in groups[1:]):
        return {}
    return by_stage


def _resolve_annual(res: Resolution, candidates: Sequence[FeeTerm],
                    share_class: str | None) -> Resolution:
    applicable = [t for t in candidates if _class_applicable(t, share_class)]
    if not applicable:
        res.reasons.append(REASON_CLASS_REQUIRED)
        res.candidates = [_candidate(t) for t in candidates]
        return res
    res.candidates = [_candidate(t) for t in applicable]
    rates = {round(t.rate_pct, 10) for t in applicable if t.rate_pct is not None}
    missing = [t for t in applicable if t.rate_pct is None]
    if len(rates) > 1:
        res.reasons.append(REASON_BAND_AMBIGUOUS)
        return res
    if not rates:
        res.reasons.append(REASON_RATE_MISSING)
        res.confidence = min_confidence(*(t.confidence for t in applicable))
        return res
    if missing and len(rates) == 1:
        # 有值有缺：不把缺的当 0，但也不宣称唯一值
        res.reasons.append(REASON_RATE_MISSING)
    rate = rates.pop()
    res.state = STATE_KNOWN
    res.basis = BASIS_RATE
    res.rate_pct = rate
    res.confidence = min_confidence(*(t.confidence for t in applicable if t.rate_pct is not None))
    return res


def _resolve_by_days(res: Resolution, candidates: Sequence[FeeTerm],
                     holding_days: int | None) -> Resolution:
    if holding_days is None:
        res.reasons.append("holding_days_required")
        res.candidates = [_candidate(t) for t in candidates]
        return res
    days = float(holding_days)
    if days < 0:
        raise ValueError("holding_days_negative")
    unaddressable = [t for t in candidates if t.day_band is None]
    located = [t for t in candidates if t.day_band is not None and t.day_band.contains(days)]
    res.candidates = [_candidate(t) for t in located]
    if not located:
        res.reasons.append(REASON_NOT_DAY_ADDRESSABLE if unaddressable else REASON_NO_BAND_COVERS)
        if unaddressable:
            res.candidates.extend(_candidate(t) for t in unaddressable)
        return res
    return _finalize_one_off(res, located, located[0].day_band)


def _resolve_by_amount(res: Resolution, candidates: Sequence[FeeTerm],
                       amount_cny: float | None) -> Resolution:
    banded = [t for t in candidates if t.amount_band is not None]
    if amount_cny is None:
        pool = banded or list(candidates)
        if len(pool) == 1:
            return _finalize_one_off(res, pool, pool[0].amount_band)
        res.reasons.append(REASON_AMOUNT_REQUIRED)
        res.candidates = [_candidate(t) for t in pool]
        return res
    amount = float(amount_cny)
    if amount <= 0:
        raise ValueError("amount_non_positive")
    if banded:
        # 有金额档的一律按档定位；档外的行不再兜底，否则"档不覆盖"会被
        # 无档行悄悄填上，等于把未知当已知。
        located = [t for t in banded if t.amount_band.contains(amount)]
    else:
        located = list(candidates)
    res.candidates = [_candidate(t) for t in located]
    if not located:
        res.reasons.append(REASON_NO_BAND_COVERS)
        return res
    return _finalize_one_off(res, located, located[0].amount_band)


def _finalize_one_off(res: Resolution, located: Sequence[FeeTerm],
                      band: Band | None) -> Resolution:
    rates = {round(t.rate_pct, 10) for t in located if t.rate_pct is not None}
    if len(rates) > 1:
        res.reasons.append(REASON_BAND_AMBIGUOUS)
        return res
    fixed = [t for t in located if t.rate_pct is None and t.fixed_cny is not None]
    if not rates and fixed:
        res.state = STATE_KNOWN
        res.basis = BASIS_FIXED
        res.fixed_cny = min(t.fixed_cny for t in fixed)
        res.confidence = min_confidence(*(t.confidence for t in fixed))
        res.reasons.append(REASON_FIXED_FEE)
        res.day_band = band if band is not None and band.unit == "days" else None
        res.amount_band = band if band is not None and band.unit == "cny" else None
        return res
    if not rates:
        res.reasons.append(REASON_RATE_MISSING)
        res.confidence = min_confidence(*(t.confidence for t in located))
        return res
    if len(located) > 1:
        res.reasons.append(REASON_REDUNDANT_BAND)
    res.state = STATE_KNOWN
    res.basis = BASIS_RATE
    res.rate_pct = rates.pop()
    res.confidence = min_confidence(*(t.confidence for t in located if t.rate_pct is not None))
    if band is not None:
        if band.unit == "days":
            res.day_band = band
        else:
            res.amount_band = band
    return res


def annual_total_pct(terms: Iterable[FeeTerm], *, share_class: str | None = None,
                     as_of: str | None = None) -> tuple[float | None, list[str]]:
    """年度经常性费率合计。任一 fee_kind 未知 → 总额未知（不把缺项当 0）。"""
    terms = list(terms)
    total = 0.0
    missing: list[str] = []
    for kind in ("manage", "custody", "service"):
        res = resolve_rate(terms, kind, share_class=share_class, as_of=as_of)
        if res.known and res.basis == BASIS_RATE and res.rate_pct is not None:
            total += res.rate_pct
        else:
            missing.append(kind)
    if missing:
        return None, missing
    return round(total, 10), []


# ---------------------------------------------------------------------------
# 从生产库只读装载
# ---------------------------------------------------------------------------

META_COLUMNS: dict[str, str] = {
    "manage": "mgr_fee_pct",
    "custody": "trust_fee_pct",
    # 注意：列名是 sales_fee_pct，但语义是销售服务费（与 mgr/trust 一起构成
    # fund_profile.recurring_fee_pct）。真正的"销售费"（前端一次性）生产没有列。
    "service": "sales_fee_pct",
}

_TIER_KIND_MAP = {"purchase": "purchase", "subscription": "purchase", "redemption": "redeem"}


def terms_from_db(conn: sqlite3.Connection, fcode: str, *,
                  share_class: str | None = None) -> list[FeeTerm]:
    """把 fund_fee_meta + fund_fee_tier 映射为 FeeTerm（只读，不写库）。

    share_class 用于给 tier 行打份额标签：生产 fund_fee_tier 没有份额列，
    只能继承基金的 class_letter；这是推断，confidence 标 inferred。
    """
    stored = terms_from_fee_term(conn, fcode, share_class=share_class)
    if stored:
        return stored
    terms: list[FeeTerm] = []
    try:
        meta = conn.execute(
            "SELECT fcode, mgr_fee_pct, trust_fee_pct, sales_fee_pct,"
            " source, observed_at FROM fund_fee_meta WHERE fcode=?", (fcode,)).fetchone()
    except sqlite3.OperationalError:
        meta = None
    if meta is not None:
        for kind, column in META_COLUMNS.items():
            value = _as_float(meta[column])
            terms.append(FeeTerm(
                fcode=fcode, fee_kind=kind, rate_pct=value,
                day_band=Band(None, None, True, True, "days"),
                share_class=share_class,
                source=str(meta["source"]) if "source" in meta.keys() else None,
                available_at=str(meta["observed_at"]) if meta["observed_at"] else None,
                confidence="confirmed" if value is not None else "unknown",
                raw={"column": column, "row": "fund_fee_meta"},
            ))

    try:
        rows = conn.execute(
            "SELECT fcode, kind, tier_no, amount_lo_cny, amount_hi_cny, days_lo, days_hi,"
            " rate_pct, discount_pct, fixed_cny, observed_at, raw_label"
            " FROM fund_fee_tier WHERE fcode=? ORDER BY kind, tier_no", (fcode,)).fetchall()
    except sqlite3.OperationalError:
        rows = []
    seen: set[tuple[Any, ...]] = set()
    for row in rows:
        fee_kind = _TIER_KIND_MAP.get(str(row["kind"]))
        if fee_kind is None:
            continue
        key = (fee_kind, row["tier_no"], row["days_lo"], row["days_hi"],
               row["amount_lo_cny"], row["amount_hi_cny"], row["rate_pct"],
               row["fixed_cny"], row["kind"])
        if key in seen:
            continue
        seen.add(key)
        terms.append(FeeTerm(
            fcode=fcode,
            fee_kind=fee_kind,
            rate_pct=_as_float(row["rate_pct"]),
            day_band=band_from_legacy_days(row["days_lo"], row["days_hi"]),
            amount_band=amount_band_from_row(row["amount_lo_cny"], row["amount_hi_cny"]),
            share_class=share_class,
            source="fund_fee_tier",
            available_at=str(row["observed_at"]) if row["observed_at"] else None,
            confidence="confirmed" if row["rate_pct"] is not None or row["fixed_cny"] is not None
            else "unknown",
            fixed_cny=_as_float(row["fixed_cny"]),
            discount_pct=_as_float(row["discount_pct"]),
            # 只有 purchase 类需要区分认购/申购；redeem 的 stage 留空，
            # 否则 stage 过滤会把赎回行误伤。
            stage=str(row["kind"]) if fee_kind == "purchase" else None,
            tier_no=int(row["tier_no"]) if row["tier_no"] is not None else None,
            raw={"kind": row["kind"], "raw_label": row["raw_label"]},
        ))
    return terms


def terms_from_fee_term(conn: sqlite3.Connection, fcode: str, *,
                        as_of: str | None = None,
                        share_class: str | None = None) -> list[FeeTerm]:
    """D-127：从 fund_fee_term 读可定位条款（PIT：available_at <= as_of）。

    与 terms_from_db 的区别是语义更细：区间开闭、认购/申购 stage、份额标签、
    confidence 都来自持久化行本身，不再靠调用方猜。
    """
    try:
        rows = conn.execute(
            "SELECT fee_kind, band_low_days, band_high_days, band_hi_closed,"
            " amount_low_cny, amount_high_cny, rate_pct, fixed_cny, discount_pct,"
            " share_class, stage, tier_no, source, available_at, effective_from,"
            " effective_to, confidence, raw_json"
            " FROM fund_fee_term WHERE fcode=? ORDER BY fee_kind, tier_no", (fcode,)).fetchall()
    except sqlite3.OperationalError:
        return []
    terms: list[FeeTerm] = []
    for row in rows:
        available = row["available_at"]
        if as_of and available and str(available)[:10] > str(as_of)[:10]:
            continue                      # 该条款在 as_of 之后才可观测，回测不能用
        day_band = None
        if row["band_low_days"] is not None or row["band_high_days"] is not None:
            day_band = Band(row["band_low_days"], row["band_high_days"],
                            True, bool(row["band_hi_closed"]), "days")
        amount_band = None
        if row["amount_low_cny"] is not None or row["amount_high_cny"] is not None:
            amount_band = Band(row["amount_low_cny"], row["amount_high_cny"],
                               True, False, "amount")
        terms.append(FeeTerm(
            fcode=fcode, fee_kind=str(row["fee_kind"]),
            rate_pct=_as_float(row["rate_pct"]),
            day_band=day_band, amount_band=amount_band,
            share_class=row["share_class"] or share_class,
            source=str(row["source"]) if row["source"] else "fund_fee_term",
            available_at=str(available) if available else None,
            effective_from=row["effective_from"], effective_to=row["effective_to"],
            confidence=str(row["confidence"] or "unknown"),
            fixed_cny=_as_float(row["fixed_cny"]),
            discount_pct=_as_float(row["discount_pct"]),
            stage=row["stage"], tier_no=row["tier_no"],
            raw={"raw_json": row["raw_json"]},
        ))
    return terms


def fee_applicability(conn: sqlite3.Connection, fcode: str, *,
                      holding_days: int | None = None,
                      amount_cny: float | None = None,
                      share_class: str | None = None,
                      as_of: str | None = None) -> dict[str, Any]:
    """一只基金在给定持有期/金额下的费率适用性报告（供审计与研究使用）。"""
    resolved_class = share_class
    class_source = "requested" if share_class else "unknown"
    if resolved_class is None:
        try:
            row = conn.execute(
                "SELECT class_letter FROM fund_share_class WHERE fcode=?", (fcode,)).fetchone()
        except sqlite3.OperationalError:
            row = None
        if row is not None and row["class_letter"]:
            resolved_class = str(row["class_letter"])
            class_source = "production_fund_share_class"

    terms = terms_from_db(conn, fcode, share_class=resolved_class)
    resolutions = {}
    for kind in FEE_KINDS:
        # 申购口径默认取 stage="purchase"（生产 kind='purchase' 来自"申购费率"表，
        # 'subscription' 来自"认购费率"表，见 fundana/fetch/parsers.py:702-703）。
        # 现在买入付的是申购费，认购只在募集期发生；缺省用哪一套写进 notes，
        # 不能悄悄合并两套金额档。
        one = resolve_rate(terms, kind, holding_days=holding_days, amount_cny=amount_cny,
                           share_class=resolved_class, as_of=as_of,
                           stage="purchase" if kind == "purchase" else None)
        resolutions[kind] = one.as_dict()
    total, missing = annual_total_pct(terms, share_class=resolved_class, as_of=as_of)
    redeem_bands = [t.day_band for t in terms if t.fee_kind == "redeem" and t.day_band]
    purchase_bands = [t.amount_band for t in terms if t.fee_kind == "purchase" and t.amount_band]
    unknowns = [{"fee_kind": kind, "reasons": info["reasons"]}
                for kind, info in resolutions.items() if info["state"] == STATE_UNKNOWN]
    return {
        "fcode": fcode,
        "share_class": resolved_class,
        "share_class_source": class_source,
        "holding_days": holding_days,
        "amount_cny": amount_cny,
        "terms": [t.to_json() for t in terms],
        "resolutions": resolutions,
        "annual_total_pct": total,
        "annual_missing_kinds": missing,
        "unknowns": unknowns,
        "redeem_band_health": diagnose(redeem_bands),
        "purchase_band_health": diagnose(purchase_bands),
        "confidence": min_confidence(
            *[info["confidence"] for info in resolutions.values()],
            "confirmed" if terms else "unknown",
        ),
        "notes": [
            "sales_fee_pct 语义为销售服务费（service），不是前端销售费（sales）",
            "fund_fee_tier 无份额列，份额标签继承自 fund_share_class（inferred）",
            "days_lo/days_hi 为闭区间；(None,None) 的赎回档视为 not_day_addressable",
            "purchase 默认按申购（stage=purchase，来源申购费率表）取值；认购（stage=subscription，"
            "来源认购费率表）费率不同，需显式传 stage",
        ],
    }
