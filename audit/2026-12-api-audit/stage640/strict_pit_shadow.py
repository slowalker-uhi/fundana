# -*- coding: utf-8 -*-
"""Stage 6.40 补证：严格 PIT 边界（空 computed_at、事件可见时间、Gen116/118/120 影子）。只读。"""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path

from fundana import db
from fundana.metrics import pit as metric_pit
from fundana.metrics import totalreturn as tr

DB = "file:/app/var/db/fundana.db?mode=ro&uri=true"
GENS = (116, 118, 120)


def _null_counts(conn):
    out = {}
    for tbl in ("fund_metric_daily", "fund_metric_snapshot", "fund_metric"):
        try:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(%s)" % tbl)}
            if "computed_at" in cols:
                out[tbl] = conn.execute(
                    "SELECT COUNT(*) FROM %s WHERE computed_at IS NULL" % tbl).fetchone()[0]
            else:
                out[tbl] = None
        except Exception:                                      # noqa: BLE001
            out[tbl] = None
    return out


def _events(conn):
    row = conn.execute(
        "SELECT COUNT(*) n,"
        " SUM(CASE WHEN available_at IS NULL THEN 1 ELSE 0 END) null_avail,"
        " SUM(CASE WHEN observed_at IS NULL THEN 1 ELSE 0 END) null_obs,"
        " SUM(CASE WHEN announced_at IS NULL THEN 1 ELSE 0 END) null_ann,"
        " SUM(CASE WHEN announced_at IS NOT NULL THEN 1 ELSE 0 END) ann_present,"
        " MIN(available_at) min_avail, MAX(available_at) max_avail,"
        " MIN(observed_at) min_obs, MAX(observed_at) max_obs,"
        " MIN(ex_date) min_ex, MAX(ex_date) max_ex"
        " FROM fund_corporate_action").fetchone()
    out = dict(row)
    out["ex_date_le_2026_12_21"] = conn.execute(
        "SELECT COUNT(*) FROM fund_corporate_action WHERE ex_date<='2026-12-21'").fetchone()[0]
    out["available_at_le_2026_12_21"] = conn.execute(
        "SELECT COUNT(*) FROM fund_corporate_action WHERE available_at<='2026-12-21'").fetchone()[0]
    out["available_at_gt_2026_12_21"] = conn.execute(
        "SELECT COUNT(*) FROM fund_corporate_action WHERE available_at>'2026-12-21'").fetchone()[0]
    out["ex_before_but_avail_after"] = conn.execute(
        "SELECT COUNT(*) FROM fund_corporate_action"
        " WHERE ex_date<='2026-12-21' AND available_at>'2026-12-21'").fetchone()[0]
    # 可见时间边界样本：009615 在 2026-12-21 除息、12-18 公告；看 as_of=12-18 是否被排除。
    sample = conn.execute(
        "SELECT event_id, fcode, event_type, ex_date, announced_at, available_at, observed_at"
        " FROM fund_corporate_action WHERE fcode='009615' AND ex_date='2026-12-21'").fetchone()
    if sample:
        ev18 = tr.load_events(conn, "009615", "2023-12-22", "2026-12-21", as_of="2026-12-18")
        ev21 = tr.load_events(conn, "009615", "2023-12-22", "2026-12-21", as_of="2026-12-21")
        out["boundary_sample"] = {
            "event": dict(sample),
            "load_events_asof_2026_12_18_has_ex_date": "2026-12-21" in ev18,
            "load_events_asof_2026_12_21_has_ex_date": "2026-12-21" in ev21,
        }
    out["announced_present_rows"] = [dict(r) for r in conn.execute(
        "SELECT event_id, fcode, event_type, ex_date, announced_at, available_at, observed_at"
        " FROM fund_corporate_action WHERE announced_at IS NOT NULL ORDER BY ex_date")]
    out["note"] = (
        "load_events 的可见时间用 COALESCE(available_at, announced_at, observed_at)<=as_of。"
        "当前 16877 条事件 available_at/observed_at 全非空，announced_at 仅 8 条非空；"
        "其余事件的 available_at 与除息日同日（不是公告时间），observed_at 为 2026-12 回填时间。"
        "因此严格 PIT 只能证明 ex_date/available_at 不晚于决策日，不能证明多数事件的公告在决策时已可见；"
        "事件可见时间仍是披露边界，不把事后回填当作当时公告。")
    return out


def _run_shadow(conn, gen):
    pub = conn.execute(
        "SELECT generation, run_id, publication_id, nav_as_of, metric_as_of,"
        " screen_contract FROM publication WHERE generation=? AND status='committed'",
        (gen,)).fetchone()
    if not pub:
        return {"generation": gen, "error": "no_publication"}
    run = conn.execute("SELECT * FROM screen_run WHERE run_id=?", (pub["run_id"],)).fetchone()
    decision_at = str(run["created_at"])
    formula = str(run["formula_contract"])
    as_of = str(run["nav_as_of"])
    strict, meta = metric_pit.resolve(
        conn, as_of, formula, mode="strict", decision_at=decision_at)
    inputs = {}
    for r in conn.execute(
            "SELECT fcode, metric_json FROM screen_run_input WHERE run_id=?", (pub["run_id"],)):
        try:
            inputs[r["fcode"]] = {int(k): v for k, v in
                                  json.loads(r["metric_json"] or "{}").items()}
        except Exception:                                      # noqa: BLE001
            inputs[r["fcode"]] = {}
    cmp = {}
    for period in (365, 1095):
        both = 0
        both_defined = 0
        mismatch = 0
        only_strict = 0
        only_input = 0
        only_input_defined = 0
        input_defined = 0
        for code in set(inputs) | set(strict):
            a = (inputs.get(code) or {}).get(period)
            b = (strict.get(code) or {}).get(period)
            a_def = a is not None and a.get("annual_dec") is not None
            b_def = b is not None and b.get("annual_dec") is not None
            if a_def:
                input_defined += 1
            if a is not None and b is not None:
                both += 1
                if a_def and b_def:
                    both_defined += 1
                    for k in ("annual_dec", "mdd_dec", "years", "n_obs", "end_date"):
                        va, vb = a.get(k), b.get(k)
                        if k == "end_date":
                            va, vb = str(va or "")[:10], str(vb or "")[:10]
                        if isinstance(va, (int, float)) and isinstance(vb, (int, float)):
                            if abs(float(va) - float(vb)) > 1e-12:
                                mismatch += 1
                                break
                        elif va != vb:
                            mismatch += 1
                            break
            elif b is not None:
                only_strict += 1
            elif a is not None:
                only_input += 1
                if a_def:
                    only_input_defined += 1
        cmp[str(period)] = {
            "input_rows": sum(1 for v in inputs.values() if period in v),
            "input_defined_rows": input_defined,
            "strict_rows": sum(1 for v in strict.values() if period in v),
            "both": both, "both_defined": both_defined, "mismatch": mismatch,
            "only_strict": only_strict, "only_input": only_input,
            "only_input_defined": only_input_defined,
        }
    missing = sorted(set(inputs) - set(strict))
    return {
        "generation": gen, "publication_id": pub["publication_id"], "run_id": pub["run_id"],
        "nav_as_of": as_of, "metric_as_of": pub["metric_as_of"],
        "decision_at": decision_at, "screen_contract": pub["screen_contract"],
        "formula_contract": formula,
        "strict_meta": {k: meta.get(k) for k in (
            "mode", "source", "reason", "strict_decision_at", "original_rows",
            "original_codes", "filled_rows", "filled_codes", "filled_fields",
            "proven_fill_fields", "posthoc_unavailable_rows",
            "posthoc_unavailable_fields", "filled_periods", "snapshot_rows",
            "daily_rows", "daily_total_rows", "daily_undefined_rows")},
        "input_codes": len(inputs), "strict_codes": len(strict),
        "period_compare": cmp,
        "missing_codes_sample": missing[:20],
        "missing_codes_n": len(missing),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DB)
    ap.add_argument("--out", default="/tmp/strict_pit_shadow_result.json")
    args = ap.parse_args()
    conn = sqlite3.connect(args.db, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    out = {
        "stage": "6.40", "scope": "strict PIT boundary shadow (read-only)",
        "null_computed_at": _null_counts(conn),
        "events": _events(conn),
        "runs": [_run_shadow(conn, g) for g in GENS],
        "validation": {"production_mutated": False},
    }
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "null_computed_at": out["null_computed_at"],
        "events": {k: out["events"].get(k) for k in (
            "n", "null_avail", "null_obs", "null_ann", "ann_present",
            "available_at_le_2026_12_21", "ex_before_but_avail_after")},
        "runs": [{"generation": r["generation"], "decision_at": r["decision_at"],
                  "strict_meta": r["strict_meta"], "period_compare": r["period_compare"],
                  "missing_codes_n": r["missing_codes_n"]} for r in out["runs"]],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
