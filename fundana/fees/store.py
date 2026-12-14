"""费用阶梯落库：把 parse_jjfl 的结果写成事实表 + 规范化阶梯。

为什么单独一层：采集器（联网）与回放器（从 raw_object 重解析）必须写同一套行，
否则修了解析器还要重新联网 8,000 次。这里只做纯写入，不发请求。
"""
from __future__ import annotations

import json
from typing import Any

from .model import Tier, band_known_of, pick_redemption


def _tiers(rows: list[dict[str, Any]]) -> list[Tier]:
    # band_known 是派生字段，不能从 dict 里取（取不到就是 None，会让 _in_days 直接判不匹配）。
    out: list[Tier] = []
    for r in rows:
        fields = {k: r.get(k) for k in Tier.__dataclass_fields__ if k != "band_known"}
        t = Tier(**fields)
        t.band_known = band_known_of(t.days_lo, t.days_hi)
        out.append(t)
    return out


def redemption_rate_at(parsed: dict[str, Any], horizon_days: int) -> float | None:
    """按持有天数取赎回费率（百分点）；没有匹配档位返回 None。"""
    tier = pick_redemption(_tiers(parsed.get("redemption", [])), int(horizon_days))
    return None if tier is None else tier.rate_pct


def write_fee_tiers(conn, code: str, parsed: dict[str, Any], observed: str,
                    raw_sha: str) -> dict[str, int]:
    """替换某只基金的全部费用阶梯，并同步 fund_fee_schedule。"""
    conn.execute("DELETE FROM fund_fee_tier WHERE fcode=?", (code,))
    conn.execute("DELETE FROM fund_fee_schedule WHERE fcode=?", (code,))
    tier_rows = []
    for kind in ("purchase", "subscription", "redemption"):
        for i, t in enumerate(parsed.get(kind, []), 1):
            tier_rows.append((code, kind, i, t.get("amount_lo_cny"), t.get("amount_hi_cny"),
                              t.get("days_lo"), t.get("days_hi"), t.get("rate_pct"),
                              t.get("discount_pct"), t.get("fixed_cny"), observed, raw_sha,
                              t.get("label")))
    if tier_rows:
        conn.executemany(
            "INSERT INTO fund_fee_tier(fcode, kind, tier_no, amount_lo_cny, amount_hi_cny,"
            " days_lo, days_hi, rate_pct, discount_pct, fixed_cny, observed_at, raw_sha256,"
            " raw_label) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)", tier_rows)

    schedule_rows = []
    for i, t in enumerate(parsed.get("purchase", []), 1):
        rate = t.get("discount_pct") if t.get("discount_pct") is not None else t.get("rate_pct")
        schedule_rows.append((code, "sub", i, t.get("amount_lo_cny"), t.get("amount_hi_cny"),
                              None, None, rate, "em_jjfl", t.get("label")))
    for i, t in enumerate(parsed.get("redemption", []), 1):
        schedule_rows.append((code, "red", i, None, None, t.get("days_lo"), t.get("days_hi"),
                              t.get("rate_pct"), "em_jjfl", t.get("label")))
    if schedule_rows:
        conn.executemany(
            "INSERT INTO fund_fee_schedule(fcode, kind, tier_no, amount_lo, amount_hi, days_lo,"
            " days_hi, rate_pct, src, raw_label) VALUES(?,?,?,?,?,?,?,?,?,?)", schedule_rows)
    return {"tiers": len(tier_rows), "schedule": len(schedule_rows)}


FEE_KIND_MAP = (("purchase", "purchase"), ("subscription", "purchase"),
                ("redemption", "redeem"))


def write_fee_terms(conn, code: str, parsed: dict[str, Any], observed: str,
                    raw_sha: str, *, share_class: str | None = None,
                    confidence: str = "derived", source: str = "em_jjfl",
                    effective_from: str | None = None) -> dict[str, int]:
    """D-127：把官方费率阶梯持久化成可定位条款（fund_fee_term）。

    * 区间语义按生产口径：天数闭区间（band_hi_closed=1）、金额 hi 开区间；
    * purchase 与 subscription 都进 purchase，用 stage 区分认购/申购；
    * 管理费/托管费/销售服务费来自同一响应，写成 manage/custody/service 三条，
      不带区间（band 全 NULL），tier_no=1；
    * 幂等靠唯一表达式索引 uq_fund_fee_term_identity，重复抓取用 REPLACE 覆盖同一条款，
      不新增行；available_at 取本次观测时间，旧观测行保留（不删历史）。
    """
    rows = []
    for kind, target in FEE_KIND_MAP:
        for i, t in enumerate(parsed.get(kind) or [], 1):
            rows.append((code, target, t.get("days_lo"), t.get("days_hi"),
                         t.get("amount_lo_cny"), t.get("amount_hi_cny"),
                         t.get("rate_pct"), t.get("fixed_cny"), t.get("discount_pct"),
                         share_class, kind if kind != "redemption" else None, i,
                         source, observed, effective_from, confidence,
                         json.dumps(t, ensure_ascii=False, default=str)))
    op = parsed.get("operating") or {}
    for fee_kind, key in (("manage", "mgr_fee_pct"), ("custody", "trust_fee_pct"),
                          ("service", "sales_fee_pct")):
        val = op.get(key)
        if val is None:
            continue
        rows.append((code, fee_kind, None, None, None, None, val, None, None,
                     share_class, None, 1, source, observed, effective_from, confidence,
                     json.dumps({"field": key, "value": val}, ensure_ascii=False)))
    if not rows:
        return {"terms": 0}
    conn.executemany(
        "INSERT OR REPLACE INTO fund_fee_term(fcode, fee_kind, band_low_days, band_high_days,"
        " amount_low_cny, amount_high_cny, rate_pct, fixed_cny, discount_pct, share_class,"
        " stage, tier_no, source, available_at, effective_from, confidence, raw_json,"
        " band_hi_closed)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1)", rows)
    return {"terms": len(rows)}


def write_share_family(conn, code: str, name: str, company: str | None, *,
                       estab_date: str | None = None,
                       registry_family: str | None = None,
                       registry_class: str | None = None) -> dict[str, Any]:
    """D-127：把名称/公司推断出的族键写进 fund_share_family（带 confidence 与证据）。

    推断不是事实：confidence 原样落库（confirmed/derived/inferred/unknown），
    消费方按 confidence 决定能否当官方身份使用。
    """
    from . import share_family as sf
    inf = sf.infer_family(code, name, company, estab_date=estab_date,
                          registry_family=registry_family,
                          registry_class=registry_class)
    conn.execute(
        "INSERT INTO fund_share_family(fcode, family_key, share_class, confidence, evidence_json)"
        " VALUES(?,?,?,?,?)"
        " ON CONFLICT(fcode) DO UPDATE SET family_key=excluded.family_key,"
        " share_class=excluded.share_class, confidence=excluded.confidence,"
        " evidence_json=excluded.evidence_json",
        (code, inf.family_key, inf.share_class, inf.confidence,
         json.dumps(inf.to_json(), ensure_ascii=False, default=str)))
    return {"family_key": inf.family_key, "share_class": inf.share_class,
            "confidence": inf.confidence}


def write_fee_meta(conn, code: str, parsed: dict[str, Any], observed: str,
                   raw_sha: str) -> dict[str, Any]:
    """写基金级费率快照；赎回费 1/3 年档位只做展示与审计，不改变筛选门槛。"""
    op = parsed["operating"]
    has_discount = 1 if any(t.get("discount_pct") is not None for t in parsed["purchase"]) else 0
    red_1y = redemption_rate_at(parsed, 365)
    red_3y = redemption_rate_at(parsed, 1095)
    conn.execute(
        "INSERT INTO fund_fee_meta(fcode, mgr_fee_pct, trust_fee_pct, sales_fee_pct, has_discount,"
        " source, observed_at, raw_sha256, redemption_1y_pct, redemption_3y_pct)"
        " VALUES(?,?,?,?,?,?,?,?,?,?)"
        " ON CONFLICT(fcode) DO UPDATE SET mgr_fee_pct=excluded.mgr_fee_pct,"
        " trust_fee_pct=excluded.trust_fee_pct, sales_fee_pct=excluded.sales_fee_pct,"
        " has_discount=excluded.has_discount, source=excluded.source,"
        " observed_at=excluded.observed_at, raw_sha256=excluded.raw_sha256,"
        " redemption_1y_pct=excluded.redemption_1y_pct,"
        " redemption_3y_pct=excluded.redemption_3y_pct",
        (code, op["mgr_fee_pct"], op["trust_fee_pct"], op["sales_fee_pct"], has_discount,
         "em_jjfl", observed, raw_sha, red_1y, red_3y))
    return {"has_discount": has_discount, "redemption_1y_pct": red_1y,
            "redemption_3y_pct": red_3y}
