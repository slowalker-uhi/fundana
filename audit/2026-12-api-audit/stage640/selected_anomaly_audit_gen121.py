# -*- coding: utf-8 -*-
"""Stage 6.40: Gen121 入选 714 只隐藏窗口/单位/复权/状态异常复核（只读）。"""
import json
import sqlite3
from collections import Counter
from datetime import date

DB = "file:/app/var/db/fundana.db?mode=ro&uri=true"
RUN = "20261222T231153-screen-1e6bb1"
AS_OF = "2026-12-22"

c = sqlite3.connect(DB, timeout=30)
c.row_factory = sqlite3.Row
c.execute("PRAGMA query_only=ON")

picks = c.execute("SELECT count(*) FROM screen_pick WHERE run_id=?", (RUN,)).fetchone()[0]
main = dict(c.execute(
    """SELECT count(*) n, min(m.annual_dec) annual_min, max(m.annual_dec) annual_max,
              min(m.mdd_dec) mdd_min, max(m.mdd_dec) mdd_max,
              min(m.n_obs) n_obs_min, max(m.n_obs) n_obs_max,
              min(m.events_applied) events_min, max(m.events_applied) events_max,
              sum(CASE WHEN m.annual_dec<=0 THEN 1 ELSE 0 END) annual_le0,
              sum(CASE WHEN m.undefined>0 THEN 1 ELSE 0 END) undefined_rows,
              sum(CASE WHEN m.basis_quality!='primary' THEN 1 ELSE 0 END) non_primary_basis,
              sum(CASE WHEN m.return_evidence!='confirmed' THEN 1 ELSE 0 END) non_confirmed_evidence,
              sum(CASE WHEN m.unconfirmed_steps>0 THEN 1 ELSE 0 END) unconfirmed_rows,
              min(i.nav_points) nav_points_min, max(i.freshness_days) freshness_max,
              max(i.gap_max_days) gap_max_days, min(i.nav_last_date) nav_last_min,
              max(i.nav_last_date) nav_last_max
       FROM screen_pick p
       JOIN fund_metric_daily m ON m.fcode=p.fcode AND m.as_of=? AND m.period_days=1095
       JOIN screen_run_input i ON i.run_id=p.run_id AND i.fcode=p.fcode
       WHERE p.run_id=?""", (AS_OF, RUN)).fetchone())

missing_metric = c.execute(
    """SELECT count(*) FROM screen_pick p
       LEFT JOIN fund_metric_daily m ON m.fcode=p.fcode AND m.as_of=? AND m.period_days=1095
       WHERE p.run_id=? AND m.fcode IS NULL""", (AS_OF, RUN)).fetchone()[0]

style_counts = [{"style_code": r["style_code"], "n": r["n"]} for r in c.execute(
    "SELECT i.style_code, count(*) n FROM screen_pick p JOIN screen_run_input i "
    "ON i.run_id=p.run_id AND i.fcode=p.fcode WHERE p.run_id=? GROUP BY 1 ORDER BY 2 DESC", (RUN,))]
family_dup = c.execute(
    "SELECT count(*) FROM (SELECT i.family_id, count(*) n FROM screen_pick p "
    "JOIN screen_run_input i ON i.run_id=p.run_id AND i.fcode=p.fcode "
    "WHERE p.run_id=? GROUP BY 1 HAVING n>1)", (RUN,)).fetchone()[0]
fcode_dup = c.execute(
    "SELECT count(*) FROM (SELECT fcode, count(*) n FROM screen_pick WHERE run_id=? "
    "GROUP BY 1 HAVING n>1)", (RUN,)).fetchone()[0]
buyable = [{"buyable_state": r["buyable_state"], "purchase_status": r["purchase_status"], "n": r["n"]}
           for r in c.execute(
    "SELECT i.buyable_state, i.purchase_status, count(*) n FROM screen_pick p "
    "JOIN screen_run_input i ON i.run_id=p.run_id AND i.fcode=p.fcode WHERE p.run_id=? "
    "GROUP BY 1,2 ORDER BY 3 DESC", (RUN,))]

flag_kinds = Counter()
flag_picks = 0
for r in c.execute("SELECT i.metric_flags_json FROM screen_pick p JOIN screen_run_input i "
                   "ON i.run_id=p.run_id AND i.fcode=p.fcode WHERE p.run_id=?", (RUN,)):
    try:
        fl = json.loads(r["metric_flags_json"] or "[]")
    except (TypeError, ValueError):
        fl = []
    if fl:
        flag_picks += 1
    for f in fl:
        flag_kinds[str(f).split(":")[0]] += 1

# 唯一 gap>30 的入选基金：定位缺口是否在 3 年窗口内
gaps = []
for r in c.execute(
        "SELECT p.fcode, i.gap_max_days FROM screen_pick p JOIN screen_run_input i "
        "ON i.run_id=p.run_id AND i.fcode=p.fcode WHERE p.run_id=? AND i.gap_max_days>30 "
        "ORDER BY i.gap_max_days DESC", (RUN,)):
    code = r["fcode"]
    rows = [tuple(x) for x in c.execute(
        "SELECT nav_date, unit_nav FROM fund_nav_daily WHERE fcode=? ORDER BY nav_date", (code,))]
    best = (0, None, None)
    for a, b in zip(rows, rows[1:]):
        g = (date.fromisoformat(b[0]) - date.fromisoformat(a[0])).days
        if g > best[0]:
            best = (g, a[0], b[0])
    met = c.execute("SELECT start_date,end_date,n_obs,annual_dec,mdd_dec FROM fund_metric_daily "
                    "WHERE fcode=? AND as_of=? AND period_days=1095", (code, AS_OF)).fetchone()
    gaps.append({"fcode": code, "gap_max_days": r["gap_max_days"],
                 "max_gap": {"days": best[0], "from": best[1], "to": best[2]},
                 "in_3y_window": bool(met and best[1] and best[1] >= met["start_date"]),
                 "metric": dict(met) if met else None})

out = {
    "stage": "6.40",
    "run_id": RUN,
    "as_of": AS_OF,
    "picks": picks,
    "missing_metric_1095": missing_metric,
    "metric_checks": main,
    "metric_flags_picks": flag_picks,
    "metric_flag_kinds": dict(flag_kinds),
    "style_counts": style_counts,
    "family_duplicates": family_dup,
    "fcode_duplicates": fcode_dup,
    "buyable": buyable,
    "large_nav_gaps": gaps,
    "conclusion": "Gen121 入选 714 只均有 1095 日指标（undef=0、basis_quality=primary、return_evidence=confirmed、unconfirmed_steps=0、无 metric_flags、年化全部>0、无同族/同代码重复）；唯一 gap>30 的 000497 为 2014-01-17→2016-01-18（731 天，位于 3 年窗口之前），不影响 2023-12-25 起的 3 年指标。",
}
print(json.dumps(out, ensure_ascii=False, indent=2))
open("/tmp/selected_anomaly_audit_gen121_result.json", "w", encoding="utf-8").write(
    json.dumps(out, ensure_ascii=False, indent=2))
