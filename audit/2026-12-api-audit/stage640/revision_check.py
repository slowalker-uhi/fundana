import sqlite3,json,hashlib
from pathlib import Path
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True);c.row_factory=sqlite3.Row;c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
root=Path('/app/reports'); out=[]
for gen in (112,115,116,118,119,120):
 p=c.execute("select generation,publication_id,run_id,revision_path,manifest_sha256,nav_as_of,screen_contract,status from publication where generation=?",(gen,)).fetchone()
 rev=root/p['revision_path']; mf=rev/'validated.json'
 sha=hashlib.sha256(mf.read_bytes()).hexdigest() if mf.is_file() else None
 rp=rev/'report.json'; r=json.loads(rp.read_text(encoding='utf-8')) if rp.is_file() else None
 out.append({'generation':gen,'publication_id':p['publication_id'],'run_id':p['run_id'],
  'status':p['status'],'screen_contract':p['screen_contract'],'nav_as_of':p['nav_as_of'],
  'revision_path':p['revision_path'],'revision_exists':rev.is_dir(),
  'validated_exists':mf.is_file(),'manifest_sha_ok':sha==p['manifest_sha256'],
  'report_exists':bool(r),'report_run_id':(r or {}).get('run',{}).get('run_id')})
res={'stage':'6.40','checked':len(out),'all_ok':all(x['revision_exists'] and x['validated_exists'] and x['manifest_sha_ok'] and x['report_exists'] for x in out),'generations':out}
Path('/tmp/revision_check_result.json').write_text(json.dumps(res,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'all_ok':res['all_ok'],'checked':res['checked']}))
