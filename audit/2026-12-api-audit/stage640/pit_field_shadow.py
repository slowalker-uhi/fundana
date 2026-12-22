# -*- coding: utf-8 -*-
"""Stage 6.40 补证：Gen116/118/120 screen_run_input 逐字段 PIT 影子（只读）。"""
import json, sqlite3
from datetime import date, timedelta
from fundana.fuse.scale import scale_asof_map, share_scale_asof_map

DB='file:/app/var/db/fundana.db?mode=ro&uri=True'
GENS=(116,118,120)

def _eq(a,b):
    if a is None and b is None: return True
    if isinstance(a,(int,float)) and isinstance(b,(int,float)):
        return abs(float(a)-float(b))<=1e-6
    return str(a)==str(b)

def _latest_map(conn, sql, params):
    return {r[0]: r[1:] for r in conn.execute(sql, params)}

def run(conn, gen):
    pub=conn.execute("select generation,run_id,publication_id,nav_as_of,metric_as_of from publication where generation=? and status='committed'",(gen,)).fetchone()
    run=conn.execute("select * from screen_run where run_id=?",(pub['run_id'],)).fetchone()
    as_of=str(run['nav_as_of'])[:10]
    inputs=[dict(r) for r in conn.execute("select * from screen_run_input where run_id=?",(pub['run_id'],))]
    # as-of maps
    style={r[0]:r[1] for r in conn.execute(
        "select h.fcode,h.style_code from fund_style_history h join (select fcode,max(as_of_date) d from fund_style_history where as_of_date<=? group by fcode) x on x.fcode=h.fcode and x.d=h.as_of_date",(as_of,))}
    buy={r[0]:{'purchase_status':r[1],'buyable_state':r[2]} for r in conn.execute(
        "select b.fcode,b.purchase_status,b.buyable_state from fund_buyable_daily b join (select fcode,max(business_date) d from fund_buyable_daily where business_date<=? group by fcode) x on x.fcode=b.fcode and x.d=b.business_date",(as_of,))}
    scale=scale_asof_map(conn,as_of,45); sscale=share_scale_asof_map(conn,as_of,45)
    tenure={}
    for r in conn.execute("select fcode, min(cast(julianday(?) - julianday(start_date) as integer)) d from fund_manager_tenure where start_date<=? and (end_date is null or end_date>?) group by fcode",(as_of,as_of,as_of)):
        tenure[r[0]]=r[1]
    profile={r[0]:{'recurring_fee_pct':r[1],'max_sub_fee_pct':r[2],'max_red_fee_pct':r[3]} for r in conn.execute("select fcode,recurring_fee_pct,max_sub_fee_pct,max_red_fee_pct from fund_profile")}
    share={r[0]:{'family_id':r[1],'class_letter':r[2]} for r in conn.execute("select fcode,family_id,class_letter from fund_share_class")}
    fund={r[0]:{'identity_status':r[1],'estab_date':r[2]} for r in conn.execute("select fcode,identity_status,estab_date from fund")}
    flags={}
    for r in conn.execute("select fcode,flags_json,is_comparable from fund_metric_comparability where as_of=? and period_days=1095",(as_of,)):
        try: fl=json.loads(r[1] or '[]')
        except Exception: fl=[]
        flags[r[0]]=fl
    def cmp(field, getter):
        match=mismatch=no_asof=no_input=0; samples=[]
        for x in inputs:
            code=x['fcode']; a=x.get(field); b=getter(code)
            if b is None and a is not None:
                no_asof+=1
                if len(samples)<5: samples.append([code,a,None])
            elif a is None and b is not None:
                no_input+=1
            elif _eq(a,b):
                match+=1
            else:
                mismatch+=1
                if len(samples)<5: samples.append([code,a,b])
        return {'match':match,'mismatch':mismatch,'asof_missing':no_asof,'input_missing':no_input,'samples':samples}
    out={
      'generation':gen,'run_id':pub['run_id'],'nav_as_of':as_of,'inputs':len(inputs),
      'fields':{
        'style_code':cmp('style_code',lambda c:style.get(c)),
        'buyable_state':cmp('buyable_state',lambda c:(buy.get(c) or {}).get('buyable_state')),
        'purchase_status':cmp('purchase_status',lambda c:(buy.get(c) or {}).get('purchase_status')),
        'asset_scale_billion':cmp('asset_scale_billion',lambda c:(scale.get(c) or {}).get('asset_scale_billion')),
        'share_scale_billion':cmp('share_scale_billion',lambda c:(sscale.get(c) or {}).get('share_scale_billion')),
        'manager_tenure_min_days':cmp('manager_tenure_min_days',lambda c:tenure.get(c)),
        'recurring_fee_pct':cmp('recurring_fee_pct',lambda c:(profile.get(c) or {}).get('recurring_fee_pct')),
        'max_sub_fee_pct':cmp('max_sub_fee_pct',lambda c:(profile.get(c) or {}).get('max_sub_fee_pct')),
        'max_red_fee_pct':cmp('max_red_fee_pct',lambda c:(profile.get(c) or {}).get('max_red_fee_pct')),
        'family_id':cmp('family_id',lambda c:(share.get(c) or {}).get('family_id')),
        'identity_status':cmp('identity_status',lambda c:(fund.get(c) or {}).get('identity_status')),
        'estab_date':cmp('estab_date',lambda c:(fund.get(c) or {}).get('estab_date')),
      },
      'metric_flags':{'asof_rows':len(flags),'inputs_with_flags':sum(1 for x in inputs if json.loads(x['metric_flags_json'] or '[]'))},
      'provenance':{
        'asof_history':['style_code(fund_style_history)','buyable_state/purchase_status(fund_buyable_daily)','asset_scale/share_scale(fund_scale_history+45d lag)','manager_tenure_min_days(fund_manager_tenure)'],
        'current_only':['recurring_fee_pct','max_sub_fee_pct','max_red_fee_pct(fund_profile)','family_id(fund_share_class)','identity_status/estab_date(fund)'],
        'not_compared':['nav_points/freshness_days/gap_max_days(fund_coverage current)','risk_json/holdings evidence (frozen screen_decision)','metric values (strict_pit_shadow)'],
      },
    }
    return out

conn=sqlite3.connect(DB,timeout=15);conn.row_factory=sqlite3.Row;conn.execute('PRAGMA query_only=ON')
res={'stage':'6.40','scope':'field-level PIT shadow for Gen116/118/120','runs':[run(conn,g) for g in GENS],
     'note':'历史表可证字段逐只比对；仅当前表字段（费率/家族/身份）标 current_only，不冒充当时可见；事件公告可见时间见 strict_pit_shadow。'}
open('/tmp/pit_field_shadow_result.json','w',encoding='utf-8').write(json.dumps(res,ensure_ascii=False,indent=2))
for r in res['runs']:
 print('\nGEN',r['generation'],r['nav_as_of'],'inputs',r['inputs'])
 for k,v in r['fields'].items():
  print(' ',k,'match',v['match'],'mismatch',v['mismatch'],'asof_missing',v['asof_missing'],'input_missing',v['input_missing'])
