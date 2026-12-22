import json, sqlite3, time
from fundana import holdings_repair
conn=sqlite3.connect('/app/var/db/fundana.db',timeout=30); conn.row_factory=sqlite3.Row
t=time.time(); out=holdings_repair.repair_from_raw(conn, periods=None, dry_run=False); out['elapsed_s']=round(time.time()-t,1)
open('/tmp/holdings_repair_duplicates_actual.json','w',encoding='utf-8').write(json.dumps(out,ensure_ascii=False,indent=2))
print(json.dumps({k:out.get(k) for k in ('keys','scanned','mismatched','src_replaced','canonical_replaced','ledger_written','duplicate_rows_merged','duplicate_samples','raw_missing','sha_errors','errors','unresolved','elapsed_s')},ensure_ascii=False,indent=2))
conn.close()
