import json, sqlite3
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
def q(sql, *a):
    return [dict(r) for r in c.execute(sql, a)]
out = {}
out["tables"] = [r["name"] for r in q("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name") if "holding" in r["name"] or "screen" in r["name"] or r["name"] in ("fund","src_pzd_profile","src_zqcc_holding")]
out["fund_cols"] = [r["name"] for r in q("PRAGMA table_info(fund)")]
out["hb_cols"] = [r["name"] for r in q("PRAGMA table_info(fund_holding_bond)")]
out["n_hb"] = q("SELECT COUNT(*) n, COUNT(DISTINCT fcode) f FROM fund_holding_bond")[0]
out["periods"] = q("SELECT report_period, COUNT(*) n, COUNT(DISTINCT fcode) f FROM fund_holding_bond GROUP BY report_period ORDER BY report_period DESC LIMIT 8")
out["runs"] = q("SELECT run_id, business_date, universe_count, base_pass_count, l9_pass_count, published_count FROM screen_run ORDER BY created_at DESC LIMIT 3")
out["ledger"] = q("SELECT (SELECT COUNT(*) FROM fund_holding_disclosure) d, (SELECT COUNT(*) FROM fund_holding_disclosure_version) v")[0]
out["disc_cols"] = [r["name"] for r in q("PRAGMA table_info(fund_holding_disclosure)")]
out["meta"] = q("SELECT * FROM schema_migration ORDER BY 1 DESC LIMIT 2") if any(r["name"]=="schema_migration" for r in q("SELECT name FROM sqlite_master WHERE type='table'")) else None
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
