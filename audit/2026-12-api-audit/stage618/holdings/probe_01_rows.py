
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
def q(sql, args=()):
    return [dict(r) for r in con.execute(sql, args).fetchall()]
out = {}
codes = ["016662","003039","009309","009310","019715","019716","007429","007430","472007"]
for c in codes:
    out[c] = q("SELECT report_period, bond_code, bond_name, pct_nav, market_value_wan, bond_class FROM fund_holding_bond WHERE fcode=? AND report_period='2026Q3' ORDER BY pct_nav DESC", (c,))
out["disc_472007"] = q("SELECT * FROM fund_holding_disclosure WHERE fcode='472007' ORDER BY report_period DESC LIMIT 6")
out["disc_all_count"] = q("SELECT COUNT(*) n, COUNT(DISTINCT fcode) f FROM fund_holding_disclosure")
out["disc_scope_dist"] = q("SELECT scope, COUNT(*) n FROM fund_holding_disclosure GROUP BY scope")
out["ver_rows"] = q("SELECT * FROM fund_holding_disclosure_version ORDER BY id DESC LIMIT 20")
out["alloc"] = {}
for c in codes:
    out["alloc"][c] = q("SELECT code, business_date, asset_alloc_json FROM src_pzd_profile WHERE code=? ORDER BY business_date DESC LIMIT 1", (c,))
print(json.dumps(out, ensure_ascii=False, indent=1))
