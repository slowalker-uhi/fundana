"""Stage 6.21 · 拆分/台阶步全库分类普查（只读）。

回答一件事：把 fund_nav_daily 的每一次相邻观测跳变按"经济解释"分桶，
各桶有多少步、涉及多少只基金。分类逻辑与 fundana/metrics/evidence.py 对齐，
但用 SQL 做一次全库扫描，避免逐只基金重复读库。
"""
from __future__ import annotations
import json, sqlite3, sys
from pathlib import Path

db = Path(sys.argv[1] if len(sys.argv) > 1 else "backups/20261214T095215-pre-1.0.32/fundana.db").resolve()
out_path = Path(sys.argv[2] if len(sys.argv) > 2 else "audit/2026-12-api-audit/stage621/impact/step_census.json")
conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
SQL = """
WITH s AS (
  SELECT fcode, nav_date,
         LAG(nav_date) OVER w AS pd, LAG(unit_nav) OVER w AS pu, LAG(acc_nav) OVER w AS pa,
         unit_nav, acc_nav, growth_pct,
         julianday(nav_date) - julianday(LAG(nav_date) OVER w) AS gap
  FROM fund_nav_daily
  WHERE nav_date<='2026-12-12' AND unit_nav>0
    AND COALESCE(date_evidence,'') NOT IN ('flat_unproven','unproven_no_reference')
  WINDOW w AS (PARTITION BY fcode ORDER BY nav_date)
)
SELECT fcode, pd, nav_date, pu, unit_nav, pa, acc_nav, growth_pct, gap,
       unit_nav/pu - 1.0 AS level,
       (CASE WHEN pa>0 THEN acc_nav/pa - 1.0 END) AS acc_ret
FROM s
WHERE pu IS NOT NULL AND abs(unit_nav/pu - 1.0) > 0.005
"""
rows = conn.execute(SQL).fetchall()
buckets: dict[str, dict] = {}

def add(name: str, r) -> None:
    b = buckets.setdefault(name, {"steps": 0, "funds": set(), "examples": []})
    b["steps"] += 1
    b["funds"].add(r["fcode"])
    if len(b["examples"]) < 8:
        b["examples"].append({"fcode": r["fcode"], "prev": r["pd"], "cur": r["nav_date"],
                              "level": round(r["level"], 6),
                              "acc_ret": None if r["acc_ret"] is None else round(r["acc_ret"], 6),
                              "growth": r["growth_pct"], "gap": r["gap"]})

def near_scale(ratio: float) -> bool:
    for k in (1, 2, 3):
        for base in (10.0 ** k, 10.0 ** -k):
            if abs(ratio - base) / base <= 0.02:
                return True
    return False

def near_clean(ratio: float) -> bool:
    factors = (0.1, 0.2, 0.25, 0.4, 0.5, 1.5, 2, 3, 4, 5, 10)
    if any(abs(ratio - f) / f <= 0.005 for f in factors):
        return True
    inv = 1.0 / ratio
    return abs(inv - round(inv)) <= 0.005 and 1 <= round(inv) <= 10

def agrees(g, level) -> bool:
    if g is None or level is None:
        return False
    return abs(g / 100.0 - level) <= max(0.0015, 0.10 * abs(level))

for r in rows:
    ratio = r["unit_nav"] / r["pu"]
    lvl = r["level"]
    g = r["growth_pct"]
    acc_ret = r["acc_ret"]
    gap = r["gap"] or 0
    if acc_ret is not None and (acc_ret - lvl) > 0.01:
        add("distribution_acc_diverges", r); continue
    if near_scale(ratio) and (g is None or abs(g) <= 0.1):
        add("scale_factor_flat", r); continue
    if near_clean(ratio):
        if g is None or abs(g) <= 0.001:
            add("clean_factor_flat_growth", r)
        elif agrees(g, lvl):
            add("clean_factor_growth_matches_move", r)
        else:
            add("clean_factor_growth_disagrees", r)
        continue
    extreme = abs(lvl) > 0.5 and gap <= 30
    if extreme:
        add("extreme_step", r); continue
    if g is None:
        add("nonclean_growth_missing", r); continue
    if abs(g) <= 0.001:
        add("nonclean_pseudo_zero_growth", r); continue
    if agrees(g, lvl):
        add("nonclean_growth_matches_move", r); continue
    add("nonclean_growth_disagrees", r)

summary = {k: {"steps": v["steps"], "funds": len(v["funds"]), "examples": v["examples"]}
           for k, v in sorted(buckets.items(), key=lambda kv: -kv[1]["steps"])}
total = sum(v["steps"] for v in buckets.values())
print("total steps", total, "funds", len({r['fcode'] for r in rows}))
for k, v in summary.items():
    print(f"{k:34s} steps={v['steps']:6d} funds={v['funds']:5d}")
Path(out_path).write_text(json.dumps({"total_steps": total, "buckets": summary}, ensure_ascii=False, indent=1), encoding="utf-8")
