# -*- coding: utf-8 -*-
"""Stage 6.40: 建立 Gen120 固定 forward cohort（正式 711 + 表现规则控制组）。"""
import json
from fundana import db, forward
from fundana.config import load_config
cfg=load_config(); conn=db.connect(cfg)
run_id='20261222T200052-screen-3eedde'
pub='9cc7f33780c94fe8b3d6c6d234928125'
co=forward.create_cohort(conn,cfg,run_id,business_date='2026-12-21',publication_id=pub)
print('CREATE',json.dumps(co,ensure_ascii=False))
ev=forward.evaluate(conn,cfg,cohort_id=run_id,due_only=True,today='2026-12-22')
print('EVAL',json.dumps({k:ev.get(k) for k in ('cohort_id','horizons','counts','skipped','rows_written','note') if k in ev},ensure_ascii=False,default=str)[:2000])
row=conn.execute("select cohort_id,run_id,publication_id,business_date,is_revision,revision_of,created_at,freeze_json from forward_cohort where cohort_id=?",(run_id,)).fetchone()
print('COHORT',json.dumps(dict(row),ensure_ascii=False)[:1500])
print('MEMBERS',[(r[0],r[1]) for r in conn.execute("select role,count(*) from forward_member where cohort_id=? group by 1 order by 1",(run_id,))])
print('OBS',[(r[0],r[1]) for r in conn.execute("select status,count(*) from forward_observation where cohort_id=? group by 1 order by 1",(run_id,))])
