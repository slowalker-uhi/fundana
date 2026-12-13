import json, sqlite3
from fundana import config
cfg = config.load_config()
conn = sqlite3.connect("file:%s?mode=ro" % cfg.db_path, uri=True)
conn.row_factory = sqlite3.Row
out = {}
def rows(sql):
    try:
        return [dict(r) for r in conn.execute(sql)]
    except Exception as e:
        return [{"error": str(e)[:120]}]
out["holdings_disclosure"] = rows("SELECT fcode, report_period, scope, basis, n_holdings, sum_pct, version, source, observed_at FROM fund_holding_disclosure ORDER BY fcode, report_period")
out["fee_term_count"] = rows("SELECT COUNT(*) n, COUNT(DISTINCT fcode) funds FROM fund_fee_term")
out["fee_term_sample"] = rows("SELECT fcode, fee_kind, stage, band_low_days, band_high_days, rate_pct, share_class, confidence, available_at FROM fund_fee_term WHERE fcode='472007' ORDER BY fee_kind, band_low_days LIMIT 12")
out["share_family"] = rows("SELECT fcode, family_key, share_class, confidence FROM fund_share_family ORDER BY fcode")
print(json.dumps(out, ensure_ascii=False, indent=1))
