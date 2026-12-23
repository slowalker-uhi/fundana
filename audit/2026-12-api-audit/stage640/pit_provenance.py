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
 'identity_pit_readings': {},
 'note':'fund_fee_meta/fund_fee_tier observed_at 全部 <= 2026-12-14，早于 Gen112/116/118/120 决策；src_jbgk_profile 存有 observed_at <= 2026-12-14 的原始概况快照，可作为费率字段决策前观察证据（见 fee_pit_readings，逐字段与当前 fund_profile 比对）；identity_pit_readings 以同一决策前 jbgk 观察比对 full_name/company_name/estab_date 与当前 fund/fund_profile。没有逐日历史版本表，只能证明决策前已观察到相同值，不能证明期间未变更。fund_profile/fund 多数 updated_at 在 2026-12-22 07:38（Gen116 决策之后、Gen118 之前），对 Gen116 属事后；fund_share_class 无时间戳，family_id 与 identity_status（运作状态）只能标 current_only。',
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
for gname,gts in out['decision_times'].items():
    q='''select j.code,j.full_name jf,j.company_name jc,j.estab_date je,
                p.full_name pf,f.company_name fc,f.estab_date fe,
                (f.fcode is not null) has_fund, (p.fcode is not null) has_profile
         from (select code,full_name,company_name,estab_date,
                      row_number() over(partition by code order by observed_at desc) rn
               from src_jbgk_profile where observed_at<=?) j
         left join fund_profile p on p.fcode=j.code
         left join fund f on f.fcode=j.code where j.rn=1'''
    rows=c.execute(q,(gts,)).fetchall()
    ident={'observed_codes':len(rows),'in_fund':0,'not_in_fund':0,
           'full_name_match':0,'full_name_diff':0,'company_match':0,'company_diff':0,
           'estab_match':0,'estab_diff':0,'no_fund_profile':0,'samples':[]}
    for r in rows:
        if not r['has_fund']:
            ident['not_in_fund']+=1
            continue
        ident['in_fund']+=1
        if not r['has_profile']:
            ident['no_fund_profile']+=1
        for key,a,b in (('full_name',r['jf'],r['pf']),('company',r['jc'],r['fc']),('estab',r['je'],r['fe'])):
            if key=='full_name' and not r['has_profile']:
                continue
            if a is None and b is None:
                ident[key+'_match']+=1
            elif a is None or b is None:
                ident[key+'_diff']+=1
                if len(ident['samples'])<5: ident['samples'].append([r['code'],key,a,b])
            elif str(a)==str(b):
                ident[key+'_match']+=1
            else:
                ident[key+'_diff']+=1
                if len(ident['samples'])<5: ident['samples'].append([r['code'],key,a,b])
    out['identity_pit_readings'][gname]={'as_of':gts,**ident}
open('/tmp/pit_provenance_result.json','w',encoding='utf-8').write(json.dumps(out,ensure_ascii=False,indent=2))
print(json.dumps(out,ensure_ascii=False,indent=2))
