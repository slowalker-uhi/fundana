import json, sqlite3
from fundana import config
cfg = config.load_config()
conn = sqlite3.connect("file:%s?mode=ro" % cfg.db_path, uri=True)
conn.row_factory = sqlite3.Row
out = {}
out["family"] = [dict(r) for r in conn.execute("SELECT fcode, family_key, share_class, confidence, substr(evidence_json,1,120) ev FROM fund_share_family ORDER BY fcode")]
out["zqcc_213907"] = [dict(r) for r in conn.execute("SELECT report_period, COUNT(*) n, ROUND(SUM(pct),2) s FROM src_zqcc_holding WHERE fcode='213907' GROUP BY report_period")]
out["disclosure_all"] = [dict(r) for r in conn.execute("SELECT fcode, report_period, scope, basis, version FROM fund_holding_disclosure ORDER BY fcode, report_period")]
out["fee_terms_by_fund"] = [dict(r) for r in conn.execute("SELECT fcode, COUNT(*) n FROM fund_fee_term GROUP BY fcode")]
print(json.dumps(out, ensure_ascii=False, indent=1))
