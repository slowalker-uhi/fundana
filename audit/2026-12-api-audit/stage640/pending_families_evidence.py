# -*- coding: utf-8 -*-
"""Stage 6.40 补证：Gen118 增强 12 个待核家族逐家族证据（只读）。"""
import json, sqlite3
from collections import defaultdict
from fundana.screen import holdings_review as H, engine as E
from fundana import holdings_evidence as HE

DB='file:/app/var/db/fundana.db?mode=ro&uri=True'
RUN='20261222T073841-screen-3be3d1'
conn=sqlite3.connect(DB,timeout=15); conn.row_factory=sqlite3.Row; conn.execute('PRAGMA query_only=ON')
d=H.pending(conn, RUN, limit=100, board='bond_enhanced')
items=d.get('items') or []
fams=defaultdict(list)
for it in items:
    code=it.get('fcode')
    row=conn.execute("select family_id,style_code from screen_run_input where run_id=? and fcode=?",(RUN,code)).fetchone()
    fam=(row['family_id'] if row else code)
    fams[fam].append(code)
out=[]
for fam,codes in sorted(fams.items()):
    code=codes[0]
    st=conn.execute("select style_code from screen_decision where run_id=? and fcode=?",(RUN,code)).fetchone()['style_code']
    name=conn.execute("select name from fund where fcode=?",(code,)).fetchone()['name']
    limits=E._holdings_limits(st, conn=conn, code=code, name=name)
    ev=HE.evaluate_constraints(conn, code, '2026-12-21', limits=limits)
    re=conn.execute("select report_period,announcement_id,title,publish_date,source,raw_sha256,complete,convertible_pct,convertible_disclosed,non_rate_upper_pct,bond_total_pct,page_count from fund_report_evidence where fcode=? order by report_period desc limit 1",(code,)).fetchone()
    rows=conn.execute("select h.bond_code,h.bond_name,h.pct_nav,h.bond_class,i.identity_state,i.issuer,i.issuer_type,i.bond_type from fund_holding_bond h left join fund_holding_bond_identity i on i.bond_code=h.bond_code and i.bond_name=h.bond_name where h.fcode=? and h.report_period='2026Q3' order by h.pct_nav desc",(code,)).fetchall()
    cons=[{k:c.get(k) for k in ('name','limit','verdict','known_lb','upper_bound','unknown_mass','basis','reason','evidence_source')} for c in (ev.get('constraints') or [])]
    unknown=[c['name'] for c in cons if c.get('verdict')=='unknown']
    out.append({
      'family':fam,'codes':codes,'representative':code,'style_code':st,'name':name,
      'pending_reasons': sorted({r for it in items if it.get('fcode') in codes for r in (it.get('reason_codes') or [])}),
      'state':ev.get('state'),'report_period':ev.get('report_period'),'scope':ev.get('scope'),
      'report_evidence': dict(re) if re else None,
      'top_holdings_2026Q3':[dict(r) for r in rows],
      'constraints':cons,'unknown_constraints':unknown,
      'conclusion':('still_unknown: 公开季报仅披露前5大债券/类别合计，缺发行人级明细与完整前十债券，无法证明 credit_issuer <=35%；按规则保持待核，不写成超限、不补0。' if unknown else 'resolved'),
    })
res={'stage':'6.40','run_id':RUN,'board':'bond_enhanced','families':len(out),
     'family_codes':[x['representative'] for x in out],
     'unknown_families':[x['representative'] for x in out if x['unknown_constraints']],
     'note':'只读补证；12 家族均维持 holdings_unknown（006896 credit_issuer limited_pass 但 top10 unknown）；公开季报 5.5 仅披露前五大债券，无发行人级/完整前十债券证据。',
     'items':out}
open('/tmp/pending_families_evidence.json','w',encoding='utf-8').write(json.dumps(res,ensure_ascii=False,indent=2))
print(json.dumps({'families':res['families'],'unknown':len(res['unknown_families']),
                  'codes':[ (x['representative'],x['unknown_constraints']) for x in out]},ensure_ascii=False,indent=2))
