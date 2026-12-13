
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
def q(sql, args=()):
    return [dict(r) for r in con.execute(sql, args).fetchall()]

out = {}
out["schema"] = q("SELECT name, sql FROM sqlite_master WHERE type='table' AND name IN ('fund_holding_bond','fund_holding_disclosure','fund_holding_disclosure_version')")
out["schema_version"] = q("SELECT * FROM schema_migration ORDER BY 1 DESC LIMIT 5") if q("SELECT name FROM sqlite_master WHERE name='schema_migration'") else None
codes = ["016662","003039","009309","009310","019715","019716","007429","007430","472007"]
per = {}
for c in codes:
    per[c] = q("SELECT report_period, COUNT(*) n, ROUND(SUM(pct_nav),4) s FROM fund_holding_bond WHERE fcode=? GROUP BY report_period ORDER BY report_period DESC LIMIT 8", (c,))
out["periods"] = per
out["disc"] = q("SELECT * FROM fund_holding_disclosure ORDER BY fcode, report_period DESC LIMIT 60")
out["disc_ver_count"] = q("SELECT COUNT(*) n FROM fund_holding_disclosure_version")
print(json.dumps(out, ensure_ascii=False, indent=1))
