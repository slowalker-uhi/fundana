import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
rows=c.execute("SELECT formula_contract, COUNT(*) n, SUM(CASE WHEN raw_sortino IS NOT NULL THEN 1 ELSE 0 END) rs, MIN(as_of) mn, MAX(as_of) mx FROM fund_metric_daily WHERE period_days=365 GROUP BY formula_contract").fetchall()
print([dict(r) for r in rows])
rows=c.execute("SELECT as_of, COUNT(*) n, SUM(CASE WHEN raw_sortino IS NOT NULL THEN 1 ELSE 0 END) rs FROM fund_metric_daily WHERE period_days=365 AND as_of>='2026-12-01' GROUP BY as_of ORDER BY as_of").fetchall()
print([dict(r) for r in rows])
