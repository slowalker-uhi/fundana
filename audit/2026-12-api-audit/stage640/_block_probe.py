import sqlite3,json
from fundana import db
from fundana.fetch import parsers
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro&uri=true',timeout=30);c.row_factory=sqlite3.Row;c.execute('PRAGMA query_only=ON')
sha=c.execute("select raw_sha256 from src_zqcc_holding where code='000028' and report_period='2019Q2' and raw_sha256 is not null limit 1").fetchone()[0]
b=db.get_raw(c,sha).decode('utf-8','replace')
p=parsers.parse_zqcc(b)
print('blocks',[(x['period'],len(x['rows'])) for x in p['blocks']])
for i,x in enumerate(p['blocks']):
 if x['period']=='2019Q2':
  print('block',i,x['rows'])
