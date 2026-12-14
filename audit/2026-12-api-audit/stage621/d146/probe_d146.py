# D-146 取证：1547 冻结快照里 72 行数值漂移的真实根因（实现/输入/证据/配置）
# 只读；本机库副本。变体实验：A 当前输入 / B 忽略 date_evidence 过滤 / C acc_nav:=unit_nav
import json, sqlite3, sys
from pathlib import Path

ROOT = Path(r"C:/Users/nick/Documents/fund/fund")
sys.path.insert(0, str(ROOT))
from fundana.metrics import contract, risk, window as W  # noqa: E402

DB = r"file:C:/Users/nick/Documents/fund/fund/.tmp/shadow621/var/db/fundana.db?mode=ro"
RUN = "20261212T225733-screen-d8fcf4"
FIELDS = ("annual_dec", "vol_dec", "mdd_dec", "sharpe", "sortino", "calmar_dec")
RF, MAR, TD = 0.0164, 0.0, 252

conn = sqlite3.connect(DB, uri=True)
conn.row_factory = sqlite3.Row
q = lambda s, a=(): conn.execute(s, a).fetchall()
one = lambda s, a=(): conn.execute(s, a).fetchone()

sel = ", ".join(["json_extract(s.values_json,'$.%s') f_%s" % (f, f) for f in FIELDS]
                + ["m.%s m_%s" % (f, f) for f in FIELDS])
rows = q("""SELECT s.fcode, s.period_days, s.end_date
            ,""" + sel + """
            FROM publication_metric_snapshot s
            LEFT JOIN fund_metric m ON m.fcode=s.fcode AND m.period_days=s.period_days
                 AND m.formula_contract=s.formula_contract
            WHERE s.run_id=? ORDER BY s.fcode, s.period_days""", (RUN,))
print("snapshot rows", len(rows), file=sys.stderr)


def diff(row):
    out = {}
    for f in FIELDS:
        a, b = row["f_" + f], row["m_" + f]
        if a is None and b is None:
            continue
        if a is None or b is None or abs(float(a) - float(b)) > 0:
            out[f] = [a, b]
    return out


diffs = [r for r in rows if diff(r)]
print("diff rows", len(diffs), file=sys.stderr)
codes = sorted({r["fcode"] for r in diffs})


def load(code, variant):
    base = ("SELECT nav_date, unit_nav, acc_nav, growth_pct, revision_no, date_evidence"
            " FROM fund_nav_daily WHERE fcode=? AND nav_date<=?")
    if variant == "A":
        sql = base + " AND COALESCE(date_evidence,'') NOT IN ('flat_unproven','unproven_no_reference')"
    else:
        sql = base
    raw = q(sql + " ORDER BY nav_date", (code, "2026-12-11"))
    out = []
    for r in raw:
        unit, acc = r["unit_nav"], r["acc_nav"]
        if variant == "C" and acc is not None:
            acc = unit
        out.append(W.NavRow(r["nav_date"], unit, acc, r["growth_pct"]))
    return out, raw


def recompute(rows_series, pd_days, as_of):
    win = W.build_window(rows_series, pd_days, as_of, 7, None)
    rets, basis, proxy = W.resolve_returns(win, win.anchor_row, {})
    fatal = [x for x in win.reasons if x.startswith(("empty_window", "insufficient_points", "coverage_gap", "gap_exceeded"))]
    if not rets or fatal or win.unconfirmed_steps:
        return {"sharpe": None, "calmar_dec": None, "annual_dec": None, "sortino": None,
                "n": win.n, "basis": basis, "blocked": bool(fatal) or bool(win.unconfirmed_steps)}
    m = risk.compute(rets, win.return_span_days or win.span_days, risk_free_rate=RF, mar=MAR,
                     period_days=pd_days, trading_days=TD, caps=contract.CAPS)
    m.update({"n": win.n, "basis": basis, "blocked": False})
    return m


result = {"run_id": RUN, "rows": len(rows), "diff_rows": len(diffs), "codes": len(codes), "detail": []}
cache = {}
for r in diffs:
    code, pd_days = r["fcode"], r["period_days"]
    entry = {"fcode": code, "period_days": pd_days, "end_date": r["end_date"],
             "frozen": {f: r["f_" + f] for f in FIELDS},
             "live": {f: r["m_" + f] for f in FIELDS}, "diffs": list(diff(r))}
    for variant in ("A", "B", "C"):
        if (code, variant) not in cache:
            cache[(code, variant)] = load(code, variant)
        s, raw = cache[(code, variant)]
        m = recompute(s, pd_days, r["end_date"])
        entry[variant] = {k: m.get(k) for k in ("sharpe", "sortino", "calmar_dec", "annual_dec", "n", "basis", "blocked")}
        entry[variant + "_match"] = {
            f: (m.get(f) is not None and r["f_" + f] is not None
                and abs(float(m[f]) - float(r["f_" + f])) <= 1e-12) for f in FIELDS}
    # 输入侧证据：窗口内是否有修订行 / 日期证据变化
    s_all, raw = cache.get((code, "B")) or load(code, "B")
    start = min([x.nav_date for x in s_all], default=None)
    entry["input"] = {
        "revisions_in_series": sum(1 for x in raw if (x["revision_no"] or 0) > 0),
        "evidence_rows": sum(1 for x in raw if x["date_evidence"]),
        "rows": len(raw),
    }
    result["detail"].append(entry)

# 汇总：哪种变体能解释冻结值
def agg(key):
    hit = sum(1 for e in result["detail"] if any(e[key].values()))
    full = sum(1 for e in result["detail"] if e[key] and all(e[key].values()))
    return {"rows_any_field_match": hit, "rows_all_fields_match": full, "of": len(result["detail"])}

result["match_summary"] = {v: agg(v + "_match") for v in ("A", "B", "C")}
result["blocked_by_new_rule"] = sum(1 for e in result["detail"] if e["A"]["blocked"])
Path(ROOT / "audit/2026-12-api-audit/stage621/d146").mkdir(parents=True, exist_ok=True)
out = ROOT / "audit/2026-12-api-audit/stage621/d146/d146_result.json"
out.write_text(json.dumps(result, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
print(json.dumps(result["match_summary"], ensure_ascii=False), file=sys.stderr)
print(json.dumps({"blocked_by_new_rule": result["blocked_by_new_rule"], "rows": len(result["detail"])}, ensure_ascii=False), file=sys.stderr)
print(out)
