import json, sqlite3
from fundana import holdings_repair
conn=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro&uri=true',timeout=30)
conn.row_factory=sqlite3.Row; conn.execute('PRAGMA query_only=ON')
periods=[r[0] for r in conn.execute("select distinct report_period from fund_holding_bond order by 1")]
out=[]
for p in periods:
 d=holdings_repair.repair_from_raw(conn, periods=[p], dry_run=True)
 out.append({'period':p,'keys':d.get('keys'),'mismatched':d.get('mismatched'),'raw_missing':d.get('raw_missing'),'unresolved':d.get('unresolved'),'errors':d.get('errors')})
 print(p,out[-1])
open('/tmp/holdings_repair_period_dryrun.json','w',encoding='utf-8').write(json.dumps(out,ensure_ascii=False,indent=2))
