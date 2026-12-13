"""把生产快照装进临时库，用本次新增模块在真实数据上复算，产出 fees_check.json。

快照由 dump_snapshot.py 在容器内只读导出（uri=True & mode=ro），本脚本只在
宿主临时目录建库，跑完即删；不碰生产库、不写仓库以外的长期文件。
"""
from __future__ import annotations

import gzip
import json
import os
import sqlite3
import sys
import tempfile
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))))))
sys.path.insert(0, ROOT)

from fundana.fees import applicability as fa  # noqa: E402
from fundana.fees import share_family as sf  # noqa: E402
from fundana.fees import short_bond as sb  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SNAPSHOT = os.path.join(HERE, "snapshot.json.gz")
OUT = os.path.join(HERE, "fees_check.json")

SCHEMA = """
CREATE TABLE fund (fcode TEXT PRIMARY KEY, name TEXT, company_name TEXT,
                   estab_date TEXT, identity_status TEXT);
CREATE TABLE fund_share_class (fcode TEXT PRIMARY KEY, family_id TEXT,
                               class_letter TEXT, is_primary INTEGER);
CREATE TABLE fund_fee_meta (fcode TEXT PRIMARY KEY, mgr_fee_pct REAL,
                            trust_fee_pct REAL, sales_fee_pct REAL, has_discount INTEGER,
                            source TEXT, observed_at TEXT, redemption_1y_pct REAL,
                            redemption_3y_pct REAL);
CREATE TABLE fund_fee_tier (fcode TEXT, kind TEXT, tier_no INTEGER,
                            amount_lo_cny REAL, amount_hi_cny REAL, days_lo REAL,
                            days_hi REAL, rate_pct REAL, discount_pct REAL,
                            fixed_cny REAL, observed_at TEXT, raw_label TEXT);
CREATE TABLE fund_profile (fcode TEXT PRIMARY KEY, asset_scale_billion REAL,
                           share_scale_billion REAL, mgr_fee_pct REAL,
                           trust_fee_pct REAL, sales_fee_pct REAL,
                           recurring_fee_pct REAL, max_sub_fee_pct REAL,
                           max_red_fee_pct REAL);
CREATE TABLE fund_style (fcode TEXT, style_code TEXT, evidence_json TEXT);
CREATE TABLE fund_metric (fcode TEXT, period_days INTEGER, formula_contract TEXT,
                          sortino REAL, raw_sortino REAL, sortino_cap_hit INTEGER,
                          n_obs INTEGER, annual_dec REAL, mdd_dec REAL,
                          computed_at TEXT);
CREATE TABLE screen_pick (run_id TEXT, board TEXT, rank INTEGER, fcode TEXT);
CREATE TABLE screen_threshold (batch_id TEXT, scope TEXT, metric TEXT,
                               enter_value REAL, exit_value REAL, n INTEGER,
                               quantile REAL);
CREATE INDEX ix_tier_fcode ON fund_fee_tier(fcode, kind);
CREATE INDEX ix_metric_fcode ON fund_metric(fcode, period_days);
CREATE INDEX ix_pick_run ON screen_pick(run_id, board);
"""


def load_snapshot() -> dict:
    with gzip.open(SNAPSHOT, "rb") as fh:
        return json.loads(fh.read().decode("utf-8"))


def build_db(data: dict) -> tuple[sqlite3.Connection, str]:
    path = os.path.join(tempfile.gettempdir(), "stage618_fees_snapshot.db")
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(path + suffix):
            os.remove(path + suffix)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    beginner = {"purchase": "purchase", "redemption": "redeem"}
    for row in data["fund"]:
        conn.execute("INSERT INTO fund VALUES (?,?,?,?,?)",
                     (row["fcode"], row["name"], row["company_name"],
                      row["estab_date"], row["identity_status"]))
    for row in data["share"]:
        conn.execute("INSERT OR REPLACE INTO fund_share_class VALUES (?,?,?,?)",
                     (row["fcode"], row["family_id"], row["class_letter"], row["is_primary"]))
    for row in data["meta"]:
        conn.execute("INSERT OR REPLACE INTO fund_fee_meta VALUES (?,?,?,?,?,?,?,?,?)",
                     (row["fcode"], row["mgr_fee_pct"], row["trust_fee_pct"],
                      row["sales_fee_pct"], row["has_discount"], row["source"],
                      row["observed_at"], row["redemption_1y_pct"], row["redemption_3y_pct"]))
    conn.executemany(
        "INSERT INTO fund_fee_tier VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        [(r["fcode"], r["kind"], r["tier_no"], r["amount_lo_cny"], r["amount_hi_cny"],
          r["days_lo"], r["days_hi"], r["rate_pct"], r["discount_pct"], r["fixed_cny"],
          r["observed_at"], r["raw_label"]) for r in data["tier"]])
    for row in data["profile"]:
        conn.execute("INSERT OR REPLACE INTO fund_profile VALUES (?,?,?,?,?,?,?,?,?)",
                     (row["fcode"], row["asset_scale_billion"], row["share_scale_billion"],
                      row["mgr_fee_pct"], row["trust_fee_pct"], row["sales_fee_pct"],
                      row["recurring_fee_pct"], row["max_sub_fee_pct"], row["max_red_fee_pct"]))
    evidence = {r["fcode"]: r["evidence_json"] for r in data["style_short_ev"]}
    conn.executemany(
        "INSERT INTO fund_style VALUES (?,?,?)",
        [(r["fcode"], r["style_code"], evidence.get(r["fcode"])) for r in data["style"]])
    conn.executemany(
        "INSERT INTO fund_metric VALUES (?,?,?,?,?,?,?,?,?,?)",
        [(r["fcode"], r["period_days"], r["formula_contract"], r["sortino"],
          r["raw_sortino"], r["sortino_cap_hit"], r["n_obs"], r["annual_dec"],
          r["mdd_dec"], r["computed_at"]) for r in data["metric_latest"]])
    conn.executemany("INSERT INTO screen_pick VALUES (?,?,?,?)",
                     [(r["run_id"], r["board"], r["rank"], r["fcode"]) for r in data["pick"]])
    conn.executemany("INSERT INTO screen_threshold VALUES (?,?,?,?,?,?,?)",
                     [(r["batch_id"], r["scope"], r["metric"], r["enter_value"],
                       r["exit_value"], r["n"], r["quantile"]) for r in data["threshold"]])
    conn.commit()
    return conn, path


def fee_universe(conn: sqlite3.Connection, data: dict) -> dict:
    total_funds = conn.execute("SELECT COUNT(*) FROM fund").fetchone()[0]
    meta_rows = conn.execute("SELECT COUNT(*) FROM fund_fee_meta").fetchone()[0]
    dual = conn.execute(
        "SELECT COUNT(*) FROM fund_fee_meta WHERE redemption_1y_pct IS NOT NULL"
        " AND redemption_3y_pct IS NOT NULL").fetchone()[0]
    any_red = conn.execute(
        "SELECT COUNT(*) FROM fund_fee_meta WHERE redemption_1y_pct IS NOT NULL"
        " OR redemption_3y_pct IS NOT NULL").fetchone()[0]
    kinds = [dict(r) for r in conn.execute(
        "SELECT kind, COUNT(*) n, COUNT(DISTINCT fcode) funds FROM fund_fee_tier"
        " GROUP BY kind ORDER BY n DESC")]
    bands = [dict(r) for r in conn.execute(
        "SELECT days_lo, days_hi, COUNT(*) n FROM fund_fee_tier WHERE kind='redemption'"
        " GROUP BY days_lo, days_hi ORDER BY n DESC LIMIT 12")]
    rate_null_fixed = conn.execute(
        "SELECT COUNT(*) FROM fund_fee_tier WHERE rate_pct IS NULL").fetchone()[0]
    fixed_rows = conn.execute(
        "SELECT COUNT(*) FROM fund_fee_tier WHERE fixed_cny IS NOT NULL").fetchone()[0]
    rate_null_fixed_purchase = conn.execute(
        "SELECT COUNT(*) FROM fund_fee_tier WHERE kind IN ('purchase','subscription')"
        " AND rate_pct IS NULL AND fixed_cny IS NOT NULL").fetchone()[0]
    discount_rows = conn.execute(
        "SELECT COUNT(*) FROM fund_fee_tier WHERE discount_pct IS NOT NULL").fetchone()[0]
    meta_missing = conn.execute(
        "SELECT COUNT(*) FROM fund WHERE fcode NOT IN (SELECT fcode FROM fund_fee_meta)"
    ).fetchone()[0]
    # fee_meta 里有、fund 表里没有的代码：孤儿费率，不能静默计入覆盖率
    orphan_rows = [dict(r) for r in conn.execute(
        "SELECT m.fcode, m.source, m.observed_at FROM fund_fee_meta m"
        " LEFT JOIN fund f ON f.fcode=m.fcode WHERE f.fcode IS NULL ORDER BY m.fcode")]
    tier_orphan_rows = conn.execute(
        "SELECT COUNT(*) FROM fund_fee_tier t WHERE t.fcode NOT IN (SELECT fcode FROM fund)"
    ).fetchone()[0]
    return {
        "funds": total_funds,
        "fee_meta_rows": meta_rows,
        "coverage_pct": round(meta_rows / total_funds * 100.0, 2) if total_funds else None,
        "funds_without_fee_meta": meta_missing,
        "dual_redemption_value": {"count": dual, "pct": round(dual / meta_rows * 100.0, 2)},
        "any_redemption_value": any_red,
        "tier_kinds": kinds,
        "redemption_band_top": bands,
        "tier_rate_null_rows": rate_null_fixed,
        "tier_fixed_fee_rows": fixed_rows,
        "purchase_rate_null_with_fixed": rate_null_fixed_purchase,
        "discount_rows": discount_rows,
        "fee_meta_orphans": {"count": len(orphan_rows),
                             "tier_rows": tier_orphan_rows,
                             "samples": orphan_rows[:8]},
    }


def applicability_universe(conn: sqlite3.Connection) -> dict:
    rows = list(conn.execute(
        "SELECT f.fcode, s.class_letter FROM fund f"
        " LEFT JOIN fund_share_class s ON s.fcode=f.fcode"
        " LEFT JOIN fund_fee_meta m ON m.fcode=f.fcode WHERE m.fcode IS NOT NULL"))
    reason_7: Counter = Counter()
    reason_365: Counter = Counter()
    known_7 = known_365 = 0
    gap_funds = overlap_funds = not_addressable_funds = 0
    gap_from_zero_funds = interior_gap_funds = no_band_funds = 0
    tail_gap_funds = 0
    annual_all_known = 0
    annual_missing: Counter = Counter()
    purchase_known = 0
    purchase_reason: Counter = Counter()
    overlaps_total = 0
    gap_total = 0
    sample_reports: list[dict] = []
    for fcode, letter in rows:
        terms = fa.terms_from_db(conn, fcode, share_class=letter)
        r7 = fa.resolve_rate(terms, "redeem", holding_days=7, share_class=letter)
        r365 = fa.resolve_rate(terms, "redeem", holding_days=365, share_class=letter)
        if r7.known:
            known_7 += 1
        else:
            reason_7.update(r7.reasons or ["(none)"])
        if r365.known:
            known_365 += 1
        else:
            reason_365.update(r365.reasons or ["(none)"])
        bands = [t.day_band for t in terms if t.fee_kind == "redeem" and t.day_band]
        health = fa.diagnose(bands)
        if health["n_bands"] == 0:
            no_band_funds += 1
        if health["gap_from_zero"]:
            gap_from_zero_funds += 1
        if health["interior_gap_count"]:
            interior_gap_funds += 1
        if health["tail_gap"]:
            tail_gap_funds += 1
        if health["gap_count"]:
            gap_funds += 1
            gap_total += health["gap_count"]
        if health["overlap_count"]:
            overlap_funds += 1
            overlaps_total += health["overlap_count"]
        if any(t.fee_kind == "redeem" and t.day_band is None for t in terms):
            not_addressable_funds += 1
        total, missing = fa.annual_total_pct(terms, share_class=letter)
        if total is not None:
            annual_all_known += 1
        else:
            annual_missing.update(missing)
        # 与 fee_applicability 同口径：1 万元按申购（stage=purchase）取价
        pres = fa.resolve_rate(terms, "purchase", amount_cny=10000.0, share_class=letter,
                               stage="purchase")
        if pres.known:
            purchase_known += 1
        else:
            purchase_reason.update(pres.reasons or ["(none)"])
        if fcode in ("000015", "000016", "001001", "001002", "015815", "015816"):
            sample_reports.append(fa.fee_applicability(
                conn, fcode, holding_days=365, amount_cny=10000.0))
    for report in sample_reports:
        report["terms"] = report["terms"][:12]
    return {
        "funds_with_fee_meta": len(rows),
        "redeem_at_7d": {"known": known_7, "unknown": len(rows) - known_7,
                         "reasons": reason_7.most_common(8)},
        "redeem_at_365d": {"known": known_365, "unknown": len(rows) - known_365,
                           "reasons": reason_365.most_common(8)},
        "band_health": {"funds_with_no_redeem_band": no_band_funds,
                        "funds_gap_from_zero": gap_from_zero_funds,
                        "funds_with_interior_gap": interior_gap_funds,
                        "funds_with_tail_gap": tail_gap_funds,
                        "funds_with_gap": gap_funds, "gap_instances": gap_total,
                        "funds_with_overlap": overlap_funds, "overlap_instances": overlaps_total,
                        "funds_with_unaddressable_redemption_tier": not_addressable_funds},
        "annual_total": {"all_known": annual_all_known,
                         "missing_kind_counts": annual_missing.most_common(6)},
        "purchase_at_10000_stage": "purchase(申购费率表)",
        "purchase_at_10000": {"known": purchase_known,
                              "unknown": len(rows) - purchase_known,
                              "reasons": purchase_reason.most_common(6)},
        "samples": sample_reports,
    }


def main() -> None:
    data = load_snapshot()
    conn, path = build_db(data)
    try:
        result = {
            "generated_by": "audit/2026-12-api-audit/stage618/fees/analyze_snapshot.py",
            "source": {
                "db": "/app/var/db/fundana.db",
                "access": "sqlite3 uri=True mode=ro（只读）",
                "snapshot_rows": {k: len(v) if isinstance(v, list) else None for k, v in data.items()},
                "note": "快照在容器内只读导出，本脚本在临时库上复算，跑完删除临时库",
            },
            "fees": fee_universe(conn, data),
            "applicability": applicability_universe(conn),
            "share_class": sf.audit_share_class(conn),
            "share_registry_compare": sf.compare_with_registry(conn, limit=10),
            "duplicate_boards": {},
            "short_bond": {
                "analyze": sb.analyze(conn),
                "by_style": sb.cap_by_style(conn),
                "by_period": sb.cap_by_period(conn),
            },
        }
        runs = [r[0] for r in conn.execute(
            "SELECT DISTINCT run_id FROM screen_pick ORDER BY run_id DESC LIMIT 3")]
        for run_id in runs:
            result["duplicate_boards"][run_id] = sf.duplicate_board_instances(conn, run_id=run_id)
        with open(OUT, "w", encoding="utf-8") as fh:
            json.dump(result, fh, ensure_ascii=False, indent=2)
        print("wrote", OUT, os.path.getsize(OUT))
    finally:
        conn.close()
        for suffix in ("", "-wal", "-shm"):
            try:
                os.remove(path + suffix)
            except OSError:
                pass


if __name__ == "__main__":
    main()
