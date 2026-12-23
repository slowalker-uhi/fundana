import sqlite3,re
from fundana import db
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro&uri=true',timeout=30);c.row_factory=sqlite3.Row;c.execute('PRAGMA query_only=ON')
sha=c.execute("select raw_sha256 from src_zqcc_holding where code='000028' and report_period='2019Q2' and raw_sha256 is not null limit 1").fetchone()[0]
b=db.get_raw(c,sha).decode('utf-8','replace')
m=re.search(r'content:"(.*?)",\s*arryear:',b,re.S); content=m.group(1).replace("\\'","'").replace('\\"','"')
starts=[mm.start() for mm in re.finditer(r"<div class=['\"]boxitem",content)]
for i,s in enumerate(starts):
 e=starts[i+1] if i+1<len(starts) else len(content)
 block=content[s:e]
 print(i,'has2019Q2', '2019Q2' in block, '2019年2季度' in block,'tables',block.count('<table'),'rows',len(re.findall('<tr',block)))
 if '2019年2季度' in block:
  tables=re.findall(r'<table[^>]*>.*?</table>',block,re.S)
  print('  ntables',len(tables))
  for j,tbl in enumerate(tables):
   hdr=re.findall(r'<th[^>]*>(.*?)</th>',tbl,re.S)
   rows=re.findall(r'<tr[^>]*>(.*?)</tr>',tbl,re.S)
   print('  table',j,'hdr',hdr,'nrows',len(rows))
   for r in rows[1:5]: print('   ',re.sub('<[^>]+>','|',r)[:160])
