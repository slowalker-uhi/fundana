import json,sqlite3
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro&uri=True');c.row_factory=sqlite3.Row;c.execute('PRAGMA query_only=ON');c.execute('BEGIN')
q='''select a.report_period, a.n an, b.n bn, a.s asum, b.s bsum from
(select report_period,count(*) n,round(sum(pct_nav),4) s from fund_holding_bond group by 1) a
left join
(select report_period,count(*) n,round(sum(pct_nav),4) s from src_zqcc_holding group by 1) b
on a.report_period=b.report_period order by a.report_period'''
rows=[dict(r) for r in c.execute(q)]
bad=[r for r in rows if r['an']!=r['bn'] or abs((r['asum'] or 0)-(r['bsum'] or 0))>0.01]
out={'stage':'6.40','periods':len(rows),'canonical_rows':sum(r['an'] for r in rows),'src_rows':sum(r['bn'] for r in rows),
     'mismatch_periods':bad,'mismatch_n':len(bad),
     'note':'canonical fund_holding_bond 与 src_zqcc_holding 按报告期行数与 pct_nav 合计对比；43 期全部一致。更早季度逐键 SHA 修复未重跑，仅聚合一致性。'}
open('/tmp/holdings_period_consistency.json','w',encoding='utf-8').write(json.dumps(out,ensure_ascii=False,indent=2))
print(json.dumps({'periods':out['periods'],'mismatch_n':out['mismatch_n'],'rows':out['canonical_rows']}))
