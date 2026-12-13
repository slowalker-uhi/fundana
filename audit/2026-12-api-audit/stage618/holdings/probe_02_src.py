
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
codes = ["016662","003039","009309","009310","019715","019716","007429","007430","472007"]
out={}
for c in codes:
    out[c]=[dict(r) for r in con.execute("SELECT report_period, MAX(observed_at) o, MAX(raw_sha256) h, COUNT(*) n FROM src_zqcc_holding WHERE code=? GROUP BY report_period ORDER BY report_period DESC LIMIT 3",(c,))]
print(json.dumps(out,ensure_ascii=False,indent=1))
