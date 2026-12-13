import json, sqlite3
from fundana import config
cfg = config.load_config()
conn = sqlite3.connect("file:%s?mode=ro" % cfg.db_path, uri=True)
conn.row_factory = sqlite3.Row
def one(sql, *a):
    try:
        r = conn.execute(sql, a).fetchone()
        return dict(r) if r else None
    except Exception as e:
        return {"error": str(e)[:140]}
out = {}
out["tables_migr"] = [r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE '%migr%'")]
out["fee_term"] = one("SELECT COUNT(*) n, COUNT(DISTINCT fcode) funds, MIN(available_at) first_at, MAX(available_at) last_at FROM fund_fee_term")
out["fee_term_kinds"] = [dict(r) for r in conn.execute("SELECT fee_kind, stage, COUNT(*) n FROM fund_fee_term GROUP BY fee_kind, stage ORDER BY n DESC")]
out["share_family"] = one("SELECT COUNT(*) n, SUM(CASE WHEN confidence='high' THEN 1 ELSE 0 END) high FROM fund_share_family")
out["holdings_disclosure"] = one("SELECT COUNT(*) n, COUNT(DISTINCT fcode) funds, MAX(observed_at) last_obs, SUM(CASE WHEN version>1 THEN 1 ELSE 0 END) multi_version FROM fund_holding_disclosure")
out["snapshot_prov"] = [dict(r) for r in conn.execute("SELECT provenance, COUNT(*) n FROM publication_metric_snapshot GROUP BY provenance")]
out["metric_rows"] = one("SELECT COUNT(*) n FROM fund_metric")
out["ratio_cols_filled"] = one("SELECT SUM(CASE WHEN freq IS NOT NULL THEN 1 ELSE 0 END) freq, SUM(CASE WHEN downside_dev_dec IS NOT NULL THEN 1 ELSE 0 END) dd, SUM(CASE WHEN mar_annual IS NOT NULL THEN 1 ELSE 0 END) mar FROM fund_metric")
out["cap_hit_365"] = one("SELECT SUM(sharpe_cap_hit) sh, SUM(sortino_cap_hit) so, SUM(calmar_cap_hit) c, COUNT(*) n FROM fund_metric WHERE period_days=365")
out["tables"] = one("SELECT COUNT(*) n FROM sqlite_master WHERE type='table'")
out["pub"] = one("SELECT publication_id, generation, nav_as_of, metric_as_of, coverage_pct FROM publication ORDER BY rowid DESC LIMIT 1")
out["runs"] = [dict(r) for r in conn.execute("SELECT run_id, mode, status, started_at, code_version FROM run ORDER BY rowid DESC LIMIT 3")]
print(json.dumps(out, ensure_ascii=False, default=str, indent=1))
