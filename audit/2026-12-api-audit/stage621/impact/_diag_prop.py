import json, sqlite3
from pathlib import Path
db = Path("backups/20261214T095215-pre-1.0.32/fundana.db").resolve()
c = sqlite3.connect(f"file:{db}?mode=ro", uri=True); c.row_factory = sqlite3.Row
for fcode in ("012623", "020069", "020070", "020079", "022990", "016295"):
    rows = c.execute("""
      WITH s AS (SELECT nav_date, unit_nav, acc_nav, growth_pct,
                        LAG(nav_date) OVER (ORDER BY nav_date) pd,
                        LAG(unit_nav) OVER (ORDER BY nav_date) pu,
                        LAG(acc_nav) OVER (ORDER BY nav_date) pa
                 FROM fund_nav_daily WHERE fcode=? AND unit_nav>0 ORDER BY nav_date)
      SELECT * FROM s WHERE pu IS NOT NULL AND pu>0 AND acc_nav>0 AND pa>0
        AND abs((unit_nav/pu) - (acc_nav/pa)) <= 1e-6*max(1, abs(acc_nav/pa))
        AND abs(unit_nav/pu - 1) > 0.005
        AND nav_date >= '2022-06-01'
    """, (fcode,)).fetchall()
    print("==", fcode, len(rows))
    for r in rows[:10]:
        print("  ", r["pd"], r["nav_date"], "unit", r["pu"], "->", r["unit_nav"], "acc", r["pa"], "->", r["acc_nav"],
              "growth", r["growth_pct"], "ratio=%.6f" % (r["unit_nav"]/r["pu"]))
