
import sqlite3, json, math
c=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory=sqlite3.Row
Q=lambda s,*a: [dict(r) for r in c.execute(s,a)]
def pct(xs,q):
    xs=sorted(xs); n=len(xs)
    if n==0: return None
    if n==1: return xs[0]
    pos=(n-1)*q; lo=math.floor(pos); hi=math.ceil(pos)
    return xs[lo] if lo==hi else xs[lo]+(xs[hi]-xs[lo])*(pos-lo)
def stats(v):
    v=[x for x in v if x is not None]
    if not v: return {"n":0}
    return {"n":len(v),"p1":pct(v,.01),"p5":pct(v,.05),"p25":pct(v,.25),"p50":pct(v,.5),
            "p75":pct(v,.75),"p90":pct(v,.9),"p95":pct(v,.95),"p99":pct(v,.99),"max":max(v),"min":min(v)}
out={"source":"production fundana.db (mode=ro)","contract":"fundana-risk-2026.12.1","periods":{},"by_style_365":{},"reliability_365":{},"screenshot_funds":{},"rank_impact":{},"style_definition":{"styles_from":"fund_style.style_code","classifier":"style-2026.11.3"}}
C="fundana-risk-2026.12.1"
rows=Q("""select period_days, count(*) n, sum(sharpe_cap_hit) sh_hit, sum(sortino_cap_hit) so_hit, sum(calmar_cap_hit) c_hit,
 sum(case when raw_sortino is not null and raw_sortino<0 then 1 else 0 end) so_negative,
 sum(case when sortino is null then 1 else 0 end) so_null, sum(case when calmar_dec is null then 1 else 0 end) c_null,
 sum(case when sharpe is null then 1 else 0 end) sh_null, sum(case when risk_estimable=0 then 1 else 0 end) not_estimable,
 count(distinct sortino) so_distinct, count(distinct calmar_dec) c_distinct, count(distinct sharpe) sh_distinct,
 sum(case when sortino_cap_hit=1 and sortino=10.0 then 1 else 0 end) so_at_cap, sum(case when calmar_cap_hit=1 and calmar_dec=20.0 then 1 else 0 end) c_at_cap
 from fund_metric where formula_contract=? group by period_days order by period_days""",C)
for r in rows:
    p=r["period_days"]; d=dict(r)
    v=Q("select raw_sharpe,raw_sortino,raw_calmar from fund_metric where formula_contract=? and period_days=?",C,p)
    d["raw_sharpe_stats"]=stats([x["raw_sharpe"] for x in v]); d["raw_sortino_stats"]=stats([x["raw_sortino"] for x in v]); d["raw_calmar_stats"]=stats([x["raw_calmar"] for x in v])
    d["cap_rate_pct"]={"sharpe":round(100*d["sh_hit"]/d["n"],2),"sortino":round(100*d["so_hit"]/d["n"],2),"calmar":round(100*d["c_hit"]/d["n"],2)}
    out["periods"][str(p)]=d
sty=Q("""select s.style_code, count(*) n, sum(m.sortino_cap_hit) so_hit, sum(m.calmar_cap_hit) c_hit, sum(m.sharpe_cap_hit) sh_hit,
 sum(case when m.sortino is null then 1 else 0 end) so_null, sum(case when m.calmar_dec is null then 1 else 0 end) c_null,
 count(distinct m.sortino) so_distinct, count(distinct m.calmar_dec) c_distinct
 from fund_metric m join fund_style s on s.fcode=m.fcode where m.formula_contract=? and m.period_days=365 group by 1 order by n desc""",C)
for r in sty:
    d=dict(r); v=Q("""select m.raw_sortino,m.raw_calmar,m.mdd_dec,m.raw_sharpe from fund_metric m join fund_style s on s.fcode=m.fcode
      where m.formula_contract=? and m.period_days=365 and s.style_code=?""",C,r["style_code"])
    d["raw_sortino_stats"]=stats([x["raw_sortino"] for x in v]); d["raw_calmar_stats"]=stats([x["raw_calmar"] for x in v]); d["mdd_stats"]=stats([x["mdd_dec"] for x in v])
    d["cap_rate_pct"]={"sharpe":round(100*d["sh_hit"]/d["n"],2),"sortino":round(100*d["so_hit"]/d["n"],2),"calmar":round(100*d["c_hit"]/d["n"],2)}
    out["by_style_365"][r["style_code"]]=d
out["reliability_365"]["estimable_reasons"]=Q("select coalesce(risk_estimable_reason,'(none)') reason,count(*) n from fund_metric where formula_contract=? and period_days=365 group by 1 order by n desc",C)
out["reliability_365"]["mdd_zero"]=Q("select count(*) n from fund_metric where formula_contract=? and period_days=365 and mdd_dec=0",C)[0]["n"]
out["reliability_365"]["mdd_lt_10bp"]=Q("select count(*) n from fund_metric where formula_contract=? and period_days=365 and mdd_dec is not null and mdd_dec<0.001",C)[0]["n"]
out["reliability_365"]["mdd_lt_30bp"]=Q("select count(*) n from fund_metric where formula_contract=? and period_days=365 and mdd_dec is not null and mdd_dec<0.003",C)[0]["n"]
out["reliability_365"]["nobs_stats"]=stats([r["n_obs"] for r in Q("select n_obs from fund_metric where formula_contract=? and period_days=365",C)])
out["reliability_365"]["maxgap_stats"]=stats([r["max_gap_days"] for r in Q("select max_gap_days from fund_metric where formula_contract=? and period_days=365",C)])
codes=["472007","013492","011961","016662","003039","003452","003566","014456","008411","015350","013864"]
sf=Q("""select fcode,period_days,total_return_pct,annual_dec,mdd_dec,vol_dec,sharpe,raw_sharpe,sharpe_cap_hit,sortino,raw_sortino,sortino_cap_hit,
 calmar_dec,raw_calmar,calmar_cap_hit,n_obs,risk_estimable,risk_estimable_reason,max_gap_days,return_basis,basis_quality,start_date,end_date
 from fund_metric where formula_contract=? and period_days=365 and fcode in (%s)""" % ",".join("?"*len(codes)),C,*codes)
out["screenshot_funds"]={r["fcode"]:dict(r) for r in sf}
top_raw=Q("select fcode,raw_sortino,sortino from fund_metric where formula_contract=? and period_days=365 and raw_sortino is not null order by raw_sortino desc limit 300",C)
top_disp=Q("select fcode,raw_sortino,sortino from fund_metric where formula_contract=? and period_days=365 and sortino is not null order by sortino desc, raw_sortino desc limit 300",C)
out["rank_impact"]["top50_overlap"]=len({r["fcode"] for r in top_raw[:50]}&{r["fcode"] for r in top_disp[:50]})
out["rank_impact"]["top100_overlap"]=len({r["fcode"] for r in top_raw[:100]}&{r["fcode"] for r in top_disp[:100]})
out["rank_impact"]["top300_overlap"]=len({r["fcode"] for r in top_raw[:300]}&{r["fcode"] for r in top_disp[:300]})
out["rank_impact"]["raw_head"]=[dict(r) for r in top_raw[:8]]
out["rank_impact"]["display_head"]=[dict(r) for r in top_disp[:8]]
print(json.dumps(out,ensure_ascii=False,default=str))
