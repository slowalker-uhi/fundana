# -*- coding: utf-8 -*-
"""Stage 6.40 补证：费率/家族/身份等 current_only 字段的时间戳与可证边界（只读）。"""
import json, sqlite3
DB='file:/app/var/db/fundana.db?mode=ro&uri=True'
c=sqlite3.connect(DB,timeout=15); c.row_factory=sqlite3.Row; c.execute('PRAGMA query_only=ON')
def stats(t,col):
 r=c.execute(f"select count(*) n,min({col}) mn,max({col}) mx,sum(case when {col} is null then 1 else 0 end) nulls,sum(case when {col} is not null and {col}<='2026-12-18' then 1 else 0 end) before_1218,sum(case when {col} is not null and {col}<='2026-12-21' then 1 else 0 end) before_1221 from {t}").fetchone()
 return dict(r)
out={
 'stage':'6.40',
 'scope':'current_only fields provenance (read-only)',
 'tables':{
   'fund_fee_meta': stats('fund_fee_meta','observed_at'),
   'fund_fee_tier': stats('fund_fee_tier','observed_at'),
   'fund_profile': stats('fund_profile','updated_at'),
   'fund': stats('fund','updated_at'),
   'fund_share_class': {'n': c.execute('select count(*) from fund_share_class').fetchone()[0], 'has_timestamp': False},
 },
 'decision_times': {'gen116':'2026-12-21T07:38:58+08:00','gen118':'2026-12-22T07:38:58+08:00','gen120':'2026-12-22T20:00:56+08:00'},
 'note':'fund_fee_meta/fund_fee_tier observed_at 全部 <= 2026-12-14，早于 Gen116/118/120 决策；但没有历史版本表，只能证明当前快照观察时间早于决策，不能证明期间未变更。fund_profile/fund 多数 updated_at 在 2026-12-22 07:38（Gen116 决策之后、Gen118 之前），对 Gen116 属事后；fund_share_class 无时间戳，family/identity 只能标 current_only。',
}
open('/tmp/pit_provenance_result.json','w',encoding='utf-8').write(json.dumps(out,ensure_ascii=False,indent=2))
print(json.dumps(out,ensure_ascii=False,indent=2))
