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
   'src_jbgk_profile': stats('src_jbgk_profile','observed_at'),
 },
 'decision_times': {'gen112':'2026-12-17T23:00:07+08:00','gen116':'2026-12-21T07:38:58+08:00','gen118':'2026-12-22T07:38:58+08:00','gen120':'2026-12-22T20:00:56+08:00'},
 'fee_pit_readings': {},
 'note':'fund_fee_meta/fund_fee_tier observed_at 全部 <= 2026-12-14，早于 Gen112/116/118/120 决策；src_jbgk_profile 存有 observed_at <= 2026-12-14 的原始概况快照，可作为费率字段决策前观察证据（见 fee_pit_readings，逐字段与当前 fund_profile 比对）；但没有逐日历史版本表，只能证明决策前已观察到相同值，不能证明期间未变更。fund_profile/fund 多数 updated_at 在 2026-12-22 07:38（Gen116 决策之后、Gen118 之前），对 Gen116 属事后；fund_share_class 无时间戳，family/identity 只能标 current_only。',
}
for gname,gts in out['decision_times'].items():
    q='''select j.code,j.mgr_fee_pct jm,j.trust_fee_pct jt,j.sales_fee_pct js,
                p.mgr_fee_pct pm,p.trust_fee_pct pt,p.sales_fee_pct ps
         from (select code,mgr_fee_pct,trust_fee_pct,sales_fee_pct,
                      row_number() over(partition by code order by observed_at desc) rn
               from src_jbgk_profile where observed_at<=?) j
         left join fund_profile p on p.fcode=j.code where j.rn=1'''
    rows=c.execute(q,(gts,)).fetchall()
    match=diff=no_obs_profile=0; samples=[]
    for r in rows:
        if r['pm'] is None:
            no_obs_profile+=1; continue
        a=[r[k] for k in ('jm','jt','js')]; b=[r[k] for k in ('pm','pt','ps')]
        try:
            same=[None if x in (None,'') else round(float(x),6) for x in a]==[None if x in (None,'') else round(float(x),6) for x in b]
        except (TypeError,ValueError):
            same=a==b
        if same: match+=1
        else:
            diff+=1
            if len(samples)<5: samples.append({'code':r['code'],'observed':a,'current_profile':b})
    out['fee_pit_readings'][gname]={'as_of':gts,'observed_codes':len(rows),'profile_covered_match':match,
                                    'profile_value_diff':diff,'observed_no_profile':no_obs_profile,
                                    'diff_samples':samples}
open('/tmp/pit_provenance_result.json','w',encoding='utf-8').write(json.dumps(out,ensure_ascii=False,indent=2))
print(json.dumps(out,ensure_ascii=False,indent=2))
