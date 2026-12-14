import sqlite3
from pathlib import Path
db = Path("backups/20261214T095215-pre-1.0.32/fundana.db").resolve()
c = sqlite3.connect(f"file:{db}?mode=ro", uri=True); c.row_factory = sqlite3.Row
for fcode in ("002924", "016295", "019568", "012623"):
    print("==", fcode)
    rows = c.execute("""
      WITH s AS (SELECT nav_date, unit_nav, acc_nav, growth_pct, date_evidence,
                        LAG(nav_date) OVER (ORDER BY nav_date) pd,
                        LAG(unit_nav) OVER (ORDER BY nav_date) pu,
                        LAG(acc_nav) OVER (ORDER BY nav_date) pa
                 FROM fund_nav_daily WHERE fcode=? AND nav_date>='2023-06-01' ORDER BY nav_date)
      SELECT * FROM s WHERE pu IS NOT NULL AND abs(unit_nav/pu-1)>0.02
    """, (fcode,)).fetchall()
    for r in rows:
        print("  ", r["pd"], r["nav_date"], "unit", r["pu"], "->", r["unit_nav"], "acc", r["pa"], "->", r["acc_nav"],
              "growth", r["growth_pct"], "ev", r["date_evidence"], "ratio=%.6f" % (r["unit_nav"]/r["pu"]))
