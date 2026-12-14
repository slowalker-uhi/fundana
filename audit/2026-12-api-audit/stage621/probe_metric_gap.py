import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
def stat(t, where=""):
    r = c.execute(f"""SELECT COUNT(*) n,
      SUM(CASE WHEN sharpe IS NOT NULL THEN 1 ELSE 0 END) sh,
      SUM(CASE WHEN sortino IS NOT NULL THEN 1 ELSE 0 END) so,
      SUM(CASE WHEN calmar_dec IS NOT NULL THEN 1 ELSE 0 END) ca,
      SUM(CASE WHEN total_return_pct IS NOT NULL THEN 1 ELSE 0 END) tr
      FROM {t} WHERE period_days=365 {where}""").fetchone()
    return dict(r)
print("fund_metric 12.2:", stat("fund_metric"))
print("archived 12.1:", stat("fund_metric_invalid", "AND formula_contract='fundana-risk-2026.12.1'"))
r=c.execute("SELECT reason, COUNT(*) n FROM fund_metric_invalid GROUP BY reason ORDER BY n DESC LIMIT 6").fetchall()
print([dict(x) for x in r])
r=c.execute("SELECT undefined_reasons_json, COUNT(*) n FROM fund_metric WHERE period_days=365 GROUP BY undefined_reasons_json ORDER BY n DESC LIMIT 8").fetchall()
print([dict(x) for x in r])
