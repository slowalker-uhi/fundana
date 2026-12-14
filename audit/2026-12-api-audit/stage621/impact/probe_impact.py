"""Stage 6.21 · F-148 影响评估（只读，本地备份库）。

目的：在动生产之前回答三个问题。

1) 旧实现里被判成 split_unproven 的 56 只基金，新口径下有多少步变成"真实行情"、
   有多少步仍是"不可确认"？
2) 全库还有多少"单步极端台阶"（|单位净值环比|>50%、间隔<=30 天）会被隔离？
   这些基金的指标会从"有值"变成 NULL，必须知道有多少、最坏年化是多少。
3) 修复后有没有基金因为"恢复真实涨幅"而指标显著变化（旧值 vs 新值的最大差异）？

用法：
    python probe_impact.py <db_path> [--as-of 2026-12-12] [--limit N]
输出：impact_result.json
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime
from pathlib import Path

from fundana.metrics import engine


class Cfg:
    def __init__(self, root: Path):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False}}
        self.db_path = root / "unused.db"
        self.raw_dir = root / "raw"
        self.report_root = root / "reports"
        self.freeze_dir = root / "freeze"
        self.code_version = "6.21.0"

    def get(self, *keys, default=None):
        return default


def candidates_legacy(conn) -> list[str]:
    rows = conn.execute(
        "SELECT DISTINCT fcode FROM fund_metric WHERE undefined_reasons_json"
        " LIKE '%split_unproven%' ORDER BY fcode").fetchall()
    return [r[0] for r in rows]


def candidates_extreme(conn, as_of: str) -> list[dict]:
    sql = """
    WITH s AS (
      SELECT fcode, nav_date, unit_nav,
             LAG(nav_date) OVER (PARTITION BY fcode ORDER BY nav_date) AS prev_date,
             LAG(unit_nav) OVER (PARTITION BY fcode ORDER BY nav_date) AS prev_nav,
             growth_pct
      FROM fund_nav_daily
      WHERE nav_date<=? AND unit_nav>0
        AND COALESCE(date_evidence,'') NOT IN ('flat_unproven','unproven_no_reference')
    )
    SELECT fcode, prev_date, nav_date, prev_nav, unit_nav, growth_pct,
           julianday(nav_date)-julianday(prev_date) AS gap_days
    FROM s
    WHERE prev_nav IS NOT NULL AND abs(unit_nav/prev_nav-1.0)>0.5
      AND julianday(nav_date)-julianday(prev_date)<=30
    ORDER BY abs(unit_nav/prev_nav-1.0) DESC
    """
    return [dict(r) for r in conn.execute(sql, (as_of,)).fetchall()]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("db")
    ap.add_argument("--as-of", default="2026-12-12")
    ap.add_argument("--out", default="impact_result.json")
    args = ap.parse_args()
    db_path = Path(args.db).resolve()
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    cfg = Cfg(Path(".").resolve())
    result: dict = {"db": str(db_path), "as_of": args.as_of,
                    "started_at": datetime.now().isoformat(timespec="seconds")}
    legacy = candidates_legacy(conn)
    result["legacy_candidates"] = legacy
    extreme = candidates_extreme(conn, args.as_of)
    result["extreme_steps"] = extreme
    result["extreme_funds"] = sorted({r["fcode"] for r in extreme})
    funds = sorted(set(legacy) | {r["fcode"] for r in extreme})
    result["funds_total"] = len(funds)
    per_fund = []
    for fcode in funds:
        old = {r["period_days"]: dict(r) for r in conn.execute(
            "SELECT period_days, annual_dec, mdd_dec, sharpe, return_basis,"
            " undefined_reasons_json FROM fund_metric WHERE fcode=?", (fcode,))}
        try:
            out = engine.compute_fund(conn, cfg, fcode, args.as_of, dry_run=True)
        except Exception as exc:                                # noqa: BLE001
            per_fund.append({"fcode": fcode, "error": repr(exc)})
            continue
        rows = []
        for period, d in (out.get("dry") or {}).items():
            o = old.get(period) or {}
            reasons = d.get("undefined_reasons") or []
            rows.append({
                "period": period,
                "old_annual": o.get("annual_dec"), "new_annual": d.get("annual_dec"),
                "old_mdd": o.get("mdd_dec"), "new_mdd": d.get("mdd_dec"),
                "old_reasons": o.get("undefined_reasons_json"),
                "new_reasons": reasons,
                "unconfirmed_steps": d.get("unconfirmed_steps"),
                "return_evidence": d.get("return_evidence"),
                "market_move_rows": d.get("market_move_rows"),
            })
        per_fund.append({"fcode": fcode, "periods": rows,
                         "last": out.get("last"), "ok": out.get("ok")})
    result["per_fund"] = per_fund

    def _num(x):
        return x if isinstance(x, (int, float)) else None
    lost, gained, changed = [], [], []
    for f in per_fund:
        if "periods" not in f:
            continue
        for r in f["periods"]:
            oa, na = _num(r["old_annual"]), _num(r["new_annual"])
            if oa is not None and na is None:
                lost.append({"fcode": f["fcode"], "period": r["period"], "old_annual": oa,
                             "reasons": r["new_reasons"]})
            elif oa is None and na is not None:
                gained.append({"fcode": f["fcode"], "period": r["period"], "new_annual": na})
            elif oa is not None and na is not None and abs(oa - na) > 1e-9:
                changed.append({"fcode": f["fcode"], "period": r["period"],
                                "old": oa, "new": na, "delta": na - oa})
    result["summary"] = {
        "funds": len(funds), "funds_legacy": len(legacy),
        "funds_extreme": len(result["extreme_funds"]),
        "period_rows_lost": len(lost), "period_rows_gained": len(gained),
        "period_rows_changed": len(changed),
        "lost_funds": sorted({r["fcode"] for r in lost}),
        "changed_top": sorted(changed, key=lambda r: abs(r["delta"]), reverse=True)[:20],
        "lost": lost, "gained": gained[:50], "changed": changed[:50],
    }
    Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in result["summary"].items()
                      if k in ("funds", "funds_legacy", "funds_extreme",
                               "period_rows_lost", "period_rows_gained",
                               "period_rows_changed", "lost_funds")},
                     ensure_ascii=False, indent=1)[:4000])


if __name__ == "__main__":
    main()
