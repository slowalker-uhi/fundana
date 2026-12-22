# -*- coding: utf-8 -*-
"""Stage 6.38 P1-A：压力事件复投口径影子验算（只读）。

对 Gen116 正式 14 只、增强待核 16 份额（12 家族）及边界样本：
* 旧口径：risk_gate 的累计净值（acc_nav）区间收益；
* 新口径：同一区间内按日增长率 growth_pct 链式复投（分红再投近似）；
* 比较两者对 2022Q4 / 2020H1 / 2016Q4 / 近5年最差60日 硬门与关注线的影响。
只做测量，不改正式规则；缺 growth_pct 的窗口标 unknown，不用 0 补齐。
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from collections import Counter
from pathlib import Path

from fundana import risk_gate as R
from fundana.screen import thresholds as T

DB = "file:/app/var/db/fundana.db?mode=ro&uri=true"
BOUNDARY = ["003167", "010803", "006896", "006207", "006208", "002807", "017509"]


def _compound(conn, code, start, end):
    rows = conn.execute(
        "SELECT nav_date, growth_pct FROM fund_nav_daily WHERE fcode=? AND nav_date>?"
        " AND nav_date<=? ORDER BY nav_date", (code, start, end)).fetchall()
    if not rows:
        return {"pct": None, "reason": "no_rows"}
    val = 1.0
    used = 0
    missing = 0
    for r in rows:
        g = r["growth_pct"]
        if g is None:
            missing += 1
            continue
        val *= (1.0 + float(g) / 100.0)
        used += 1
    if used == 0:
        return {"pct": None, "reason": "no_growth", "missing_days": missing}
    return {"pct": round((val - 1.0) * 100.0, 2), "used_days": used,
            "missing_days": missing}


def _limits(style):
    enh = style in T.ENHANCED_STYLES
    return {
        "2022_q4": (R.ENH_STRESS_2022_BLOCK if enh else R.PURE_STRESS_2022_BLOCK,
                    R.ENH_STRESS_2022_WATCH if enh else R.PURE_STRESS_2022_WATCH),
        "2020_h1": (-6.0 if enh else -4.0, -4.0 if enh else -2.5),
        "2016_q4": (-6.0 if enh else -5.0, -4.0 if enh else -3.0),
        "worst60_5y": (R.ENH_STRESS_5Y_BLOCK if enh else R.PURE_STRESS_5Y_BLOCK,
                       R.ENH_STRESS_5Y_WATCH if enh else R.PURE_STRESS_5Y_WATCH),
    }


def _verdict(pct, block, watch):
    if pct is None:
        return "unknown"
    if pct < block:
        return "block"
    if pct < watch:
        return "watch"
    return "ok"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DB)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    c = sqlite3.connect(args.db, timeout=15)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA query_only=ON")
    run_id = "20261222T073841-screen-3be3d1"
    formal = []
    for r in c.execute(
            "SELECT p.board, p.fcode, d.style_code, f.name FROM screen_pick p"
            " JOIN screen_decision d ON d.run_id=p.run_id AND d.fcode=p.fcode"
            " JOIN fund f ON f.fcode=p.fcode WHERE p.run_id=?"
            " AND p.board IN ('bond_stable','bond_enhanced') ORDER BY p.board, p.rank",
            (run_id,)):
        formal.append(dict(r))
    pending = [dict(r) for r in c.execute(
        "SELECT DISTINCT d.fcode, d.style_code, f.name FROM screen_decision d"
        " JOIN fund f ON f.fcode=d.fcode WHERE d.run_id=? AND d.layer_reached='L8H'"
        " AND d.style_code IN (?,?,?) ORDER BY d.fcode",
        (run_id, *T.ENHANCED_STYLES))]
    codes = []
    meta = {}
    for x in formal:
        codes.append(x["fcode"]); meta[x["fcode"]] = {**x, "group": "formal_" + x["board"]}
    for x in pending:
        if x["fcode"] not in meta:
            codes.append(x["fcode"]); meta[x["fcode"]] = {**x, "group": "enhanced_pending"}
    for code in BOUNDARY:
        if code in meta:
            continue
        row = c.execute("SELECT f.fcode, f.name, d.style_code FROM fund f"
                        " LEFT JOIN screen_decision d ON d.fcode=f.fcode AND d.run_id=?"
                        " WHERE f.fcode=?", (run_id, code)).fetchone()
        if row:
            codes.append(code); meta[code] = {**dict(row), "group": "boundary"}
    out_rows = []
    summary = Counter()
    for code in codes:
        style = meta[code].get("style_code") or "bond_pure"
        stress = R.stress_risk(c, code, "2026-12-21")
        limits = _limits(style)
        row = {"fcode": code, "name": meta[code].get("name"), "style_code": style,
               "group": meta[code]["group"], "windows": {}}
        for key in ("2022_q4", "2020_h1", "2016_q4", "worst60_5y"):
            old = stress.get(key)
            if not old:
                row["windows"][key] = {"old_pct": None, "new_pct": None,
                                       "old_verdict": "not_applicable", "new_verdict": "not_applicable",
                                       "changed": False}
                continue
            new = _compound(c, code, old["start"], old["end"])
            block, watch = limits[key]
            ov = _verdict(old["pct"], block, watch)
            nv = _verdict(new["pct"], block, watch)
            changed = ov != nv
            summary["windows_compared"] += 1
            summary["changed_verdict"] += int(changed)
            summary["new_missing_growth"] += int(new["pct"] is None)
            if new["pct"] is not None:
                summary["max_abs_diff_bp"] = max(summary["max_abs_diff_bp"],
                                                 abs(float(old["pct"]) - float(new["pct"])))
            row["windows"][key] = {
                "old_pct": old["pct"], "new_pct": new["pct"],
                "start": old["start"], "end": old["end"],
                "old_verdict": ov, "new_verdict": nv,
                "block": block, "watch": watch, "changed": changed,
                "new_detail": new,
            }
        out_rows.append(row)
    out = {
        "scope": "Gen118 formal 14 + enhanced pending 12 families + boundary; acc_nav vs growth_pct compound",
        "as_of": "2026-12-21", "funds": len(out_rows),
        "summary": dict(summary),
        "rows": out_rows,
        "note": "只读影子验算；不改 risk_gate 正式阈值，缺 growth_pct 不填 0。",
    }
    text = json.dumps(out, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(json.dumps({
        "funds": len(out_rows), "summary": dict(summary),
        "003167": next((r for r in out_rows if r["fcode"] == "003167"), None),
        "changed": [{"fcode": r["fcode"], "windows": {k: v for k, v in r["windows"].items() if v.get("changed")}}
                    for r in out_rows if any(v.get("changed") for v in r["windows"].values())],
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

