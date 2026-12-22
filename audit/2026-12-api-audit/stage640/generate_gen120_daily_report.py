import json
from fundana import daily_report, db
from fundana.config import load_config
cfg=load_config(); conn=db.connect(cfg)
result={
 'daily_run_id':'20261222T200038-daily-19cdfc',
 'screen_run_id':'20261222T200052-screen-3eedde',
 'context_id':'6383ec7ea2a24c40bc4a9563b19b0a5d',
 'generation':120,'status':'ok','as_of':'2026-12-21','nav_date':'2026-12-21',
 'business_date':'2026-12-22',
}
rep=daily_report.generate(cfg,conn,business_date='2026-12-22',result=result)
print(json.dumps({'report_id':rep.get('report_id'),'kind':rep.get('kind'),'revision':rep.get('revision'),
 'generated_at':rep.get('generated_at'),'formal':rep.get('facts',{}).get('formal_publication'),
 'run':rep.get('facts',{}).get('run'),'status':rep.get('facts',{}).get('business_status'),
 'changes':rep.get('changes')},ensure_ascii=False,indent=2))
