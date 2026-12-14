
import sqlite3, sys, json
sys.path.insert(0,"/app")
from fundana.metrics import engine as E, window as W
from collections import defaultdict
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); conn.row_factory=sqlite3.Row
AO="2026-12-11"; P=365; C="fundana-risk-2026.12.1"
rows = conn.execute("SELECT fcode,total_return_pct,undefined_reasons_json,return_basis FROM fund_metric"
                    " WHERE period_days=? AND formula_contract=? AND undefined_reasons_json LIKE '%split_unproven%'",(P,C)).fetchall()
print("funds with split_unproven marker:", len(rows), file=sys.stderr)
out=[]
for r in rows:
    f=r["fcode"]; series=E.load_series(conn,f,AO)
    if not series: continue
    win=W.build_window(series,P,AO,7,14)
    prev=win.anchor_row; drops=[]
    for cur in win.rows:
        if prev is None: prev=cur; continue
        sp=W.split_ratio(cur,prev)
        if sp is not None and abs(sp-1)>0.05 and W.split_kind(sp)!="clean":
            lvl=(cur.unit_nav/prev.unit_nav-1)*100 if (cur.unit_nav and prev.unit_nav) else None
            drops.append({"d":cur.nav_date,"lvl":round(lvl,4) if lvl is not None else None,
                          "g":cur.growth_pct,"ratio":round(sp,6)})
        prev=cur
    if not drops: continue
    keep=1.0
    for x in drops:
        if x["lvl"] is not None: keep*=(1+x["lvl"]/100)
    prod=r["total_return_pct"]
    adj=((1+prod/100)*keep-1)*100 if prod is not None else None
    out.append({"fcode":f,"prod":round(prod,4) if prod is not None else None,"basis":r["return_basis"],
                "n_drop":len(drops),"drops":drops,
                "adj_total":round(adj,4) if adj is not None else None,
                "impact_pp":round(adj-prod,4) if adj is not None else None})
for o in out:
    for x in o["drops"]:
        g=x["g"]; lvl=x["lvl"]
        x["growth_agrees"]= bool(g is not None and lvl is not None and abs(g-lvl)<=max(0.15,0.1*abs(lvl)))
by_day=defaultdict(list)
for o in out:
    for x in o["drops"]:
        if x["lvl"] is not None: by_day[x["d"]].append((o["fcode"],x["lvl"]))
market={d:v for d,v in by_day.items() if len(v)>=2}
imp=[abs(o["impact_pp"]) for o in out if o["impact_pp"] is not None]
imp.sort()
def q(p): return imp[min(len(imp)-1,int(round(p*(len(imp)-1))))] if imp else None
print(json.dumps({"n_funds_marker":len(rows),"n_funds_with_split_drops":len(out),
  "n_drop_days":sum(o["n_drop"] for o in out),
  "impact_pp":{"p50":q(.5),"p90":q(.9),"max":imp[-1] if imp else None,
               "n_gt_0.5":sum(1 for x in imp if x>0.5),"n_gt_2":sum(1 for x in imp if x>2)},
  "market_days_corroborated":{d:sorted(v,key=lambda t:-abs(t[1]))[:4] for d,v in sorted(market.items(),key=lambda kv:-len(kv[1]))[:6]},
  "day_class": {"n_days":sum(o["n_drop"] for o in out),
    "n_days_growth_agrees_real_move":sum(1 for o in out for x in o["drops"] if x.get("growth_agrees")),
    "n_days_growth_disagrees_split_like":sum(1 for o in out for x in o["drops"] if not x.get("growth_agrees")),
    "funds_with_any_real_move":sum(1 for o in out if any(x.get("growth_agrees") for x in o["drops"]))},
  "impact_real_move_only": (lambda xs: {"n":len(xs),"p50":xs[len(xs)//2] if xs else None,"max":xs[-1] if xs else None})(
      sorted(abs(o["impact_pp"]) for o in out if o["impact_pp"] is not None and any(x.get("growth_agrees") for x in o["drops"]))),
  "worst10":sorted(out,key=lambda o:-(abs(o["impact_pp"]) if o["impact_pp"] is not None else -1))[:10],
  },ensure_ascii=False,indent=1))
