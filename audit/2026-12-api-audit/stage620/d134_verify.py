
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(s, a=()):
    return [dict(r) for r in conn.execute(s, a)]
out = {}
out["by_source"] = q("SELECT source, COUNT(*), COUNT(DISTINCT fcode), COUNT(DISTINCT available_at) FROM fund_fee_term GROUP BY source")
out["by_date"] = q("SELECT substr(available_at,1,10) d, COUNT(*), COUNT(DISTINCT fcode) FROM fund_fee_term WHERE source='em_jjfl_archive' GROUP BY d")
out["dup_groups"] = q("""SELECT fcode, available_at, COUNT(*) c FROM fund_fee_term WHERE source='em_jjfl_archive'
   GROUP BY fcode, available_at HAVING c>1 ORDER BY c DESC LIMIT 5""")
out["sample"] = q("SELECT fcode,fee_kind,band_low_days,band_high_days,rate_pct,stage,tier_no,available_at,effective_from,confidence,substr(raw_json,1,180) rj FROM fund_fee_term WHERE source='em_jjfl_archive' ORDER BY fcode, available_at LIMIT 3")
out["eff_from_null"] = q("SELECT COUNT(*) n FROM fund_fee_term WHERE source='em_jjfl_archive' AND effective_from IS NOT NULL")[0]["n"]
out["today_rows"] = q("SELECT COUNT(*) n FROM fund_fee_term WHERE source='em_jjfl_archive' AND substr(available_at,1,10) >= '2026-12-14'")[0]["n"]
print(json.dumps(out, ensure_ascii=False)[:3000])
