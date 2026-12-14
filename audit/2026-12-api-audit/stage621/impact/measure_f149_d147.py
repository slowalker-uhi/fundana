"""Stage 6.21 取证：F-149 缩放报价派生分红分布 + D-147 分位口径位移（只读副本）。"""
import json
import sqlite3
from pathlib import Path

DB = Path(".tmp/shadow621/var/db/fundana.db")
OUT = Path("audit/2026-12-api-audit/stage621")
OUT.mkdir(parents=True, exist_ok=True)
conn = sqlite3.connect(DB)
conn.row_factory = sqlite3.Row


def ratio_of(unit, acc):
    if not unit or not acc:
        return None
    return acc / unit


# ---- F-149：派生分红按当日 unit/acc 比值分类 ----
rows = conn.execute(
    "SELECT a.fcode, a.ex_date, a.cash_per_unit, a.verification_status,"
    " (SELECT unit_nav FROM fund_nav_daily n WHERE n.fcode=a.fcode AND n.nav_date<=a.ex_date"
    "  ORDER BY n.nav_date DESC LIMIT 1) unit,"
    " (SELECT acc_nav FROM fund_nav_daily n WHERE n.fcode=a.fcode AND n.nav_date<=a.ex_date"
    "  ORDER BY n.nav_date DESC LIMIT 1) acc"
    " FROM fund_corporate_action a WHERE a.event_type='dividend'").fetchall()
by_status = {}
derived_total = 0
derived_ratio_scale = 0
derived_ratio_scale_funds = set()
declared_total = 0
for r in rows:
    st = (r["verification_status"] or "UNKNOWN")
    by_status[st] = by_status.get(st, 0) + 1
    if st == "DERIVED_SERIES":
        derived_total += 1
        k = ratio_of(r["unit"], r["acc"])
        if k is None or k <= 0 or k < 0.2 or k > 5.0:
            derived_ratio_scale += 1
            derived_ratio_scale_funds.add(r["fcode"])
    else:
        declared_total += 1

# ---- D-147：365 天窗口 raw vs capped 的分位位移 ----
metric = [dict(r) for r in conn.execute(
    "SELECT fcode, sharpe, sortino, calmar_dec, raw_sharpe, raw_sortino, raw_calmar,"
    " sharpe_cap_hit, sortino_cap_hit, calmar_cap_hit, annual_dec, mdd_dec"
    " FROM fund_metric WHERE period_days=365 AND formula_contract='fundana-risk-2026.12.1'")]


def pct_rank(values, value):
    if value is None:
        return None
    n = sum(1 for v in values if v is not None and v < value)
    d = sum(1 for v in values if v is not None)
    return None if not d else 100.0 * n / d


def spearman(a, b):
    pairs = [(x, y) for x, y in zip(a, b) if x is not None and y is not None]
    if len(pairs) < 3:
        return None
    n = len(pairs)
    ra = sorted(range(n), key=lambda i: pairs[i][0])
    rb = sorted(range(n), key=lambda i: pairs[i][1])
    rka = [0] * n
    rkb = [0] * n
    for rank, i in enumerate(ra):
        rka[i] = rank
    for rank, i in enumerate(rb):
        rkb[i] = rank
    ma = sum(rka) / n
    mb = sum(rkb) / n
    num = sum((rka[i] - ma) * (rkb[i] - mb) for i in range(n))
    da = sum((x - ma) ** 2 for x in rka) ** 0.5
    db = sum((x - mb) ** 2 for x in rkb) ** 0.5
    return None if da * db == 0 else num / (da * db)


def _top10(scored):
    by_capped = [c for _pc, _pr, c in sorted(scored, key=lambda x: -x[0])[:10]]
    by_raw = [c for _pc, _pr, c in sorted(scored, key=lambda x: -x[1])[:10]]
    return set(by_capped) & set(by_raw)


def shift(field, raw_field):
    capped_vals = [m[field] for m in metric]
    raw_vals = [m[raw_field] if m[raw_field] is not None else m[field] for m in metric]
    deltas = []
    top_capped, top_raw = [], []
    scored = []
    for m, rv in zip(metric, raw_vals):
        pc = pct_rank(capped_vals, m[field])
        pr = pct_rank(raw_vals, rv)
        if pc is not None and pr is not None:
            deltas.append(abs(pc - pr))
            scored.append((pc, pr, m["fcode"]))
    cap_hits = sum(1 for m in metric if m.get(field.split("_")[0] + "_cap_hit") in (1, True))
    deltas.sort()
    n = len(deltas)
    scored.sort(reverse=True)
    return {
        "field": field,
        "n": n,
        "cap_hits": cap_hits,
        "mean_abs_shift": round(sum(deltas) / n, 4) if n else None,
        "p90_shift": round(deltas[int(n * 0.9) - 1], 4) if n else None,
        "max_shift": round(deltas[-1], 4) if n else None,
        "gt5_points": sum(1 for d in deltas if d > 5),
        "spearman": round(spearman([m[field] for m in metric], raw_vals) or 0, 4),
        "top10_overlap": len(_top10(scored)),
    }


res = {
    "db": str(DB),
    "f149": {
        "dividend_rows_by_status": by_status,
        "derived_total": derived_total,
        "derived_ratio_scale": derived_ratio_scale,
        "derived_ratio_scale_funds": len(derived_ratio_scale_funds),
        "declared_total": declared_total,
    },
    "d147": [shift("sortino", "raw_sortino"), shift("calmar_dec", "raw_calmar"),
             shift("sharpe", "raw_sharpe")],
}
(OUT / "impact" / "f149_d147_measure.json").parent.mkdir(parents=True, exist_ok=True)
(OUT / "impact" / "f149_d147_measure.json").write_text(
    json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
print(json.dumps(res, ensure_ascii=False, indent=1))
