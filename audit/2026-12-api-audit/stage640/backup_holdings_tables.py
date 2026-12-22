import sqlite3, time
from pathlib import Path
src=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro&uri=true',timeout=30)
src.execute('PRAGMA query_only=ON')
dst=sqlite3.connect('/tmp/holdings_pre_repair.sqlite')
t=time.time()
for tbl in ('fund_holding_bond','src_zqcc_holding','fund_holding_disclosure_version','fund_holding_quarantine'):
    sql=src.execute("select sql from sqlite_master where type='table' and name=?",(tbl,)).fetchone()[0]
    dst.execute('DROP TABLE IF EXISTS '+tbl)
    dst.execute(sql)
    cols=[r[1] for r in src.execute(f'pragma table_info({tbl})')]
    ph=','.join('?'*len(cols))
    cur=src.execute(f'select * from {tbl}')
    while True:
        rows=cur.fetchmany(10000)
        if not rows: break
        dst.executemany(f'insert into {tbl} values({ph})',rows)
    dst.commit()
    print(tbl,dst.execute(f'select count(*) from {tbl}').fetchone()[0])
print('size',Path('/tmp/holdings_pre_repair.sqlite').stat().st_size,'elapsed',round(time.time()-t,1))
dst.close(); src.close()
