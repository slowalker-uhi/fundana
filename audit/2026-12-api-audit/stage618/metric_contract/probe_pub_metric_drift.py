
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
pub = con.execute("SELECT publication_id,run_id,generation,created_at,metric_as_of,formula_contract FROM publication WHERE status='committed' ORDER BY generation DESC LIMIT 1").fetchone()
pub_at = pub["created_at"]; mas = pub["metric_as_of"]; contract = pub["formula_contract"]
codes = [r[0] for r in con.execute("SELECT DISTINCT fcode FROM screen_pick WHERE run_id=?", (pub["run_id"],))]
print("picks", len(codes))
diff = 0; same = 0; only_live = 0; only_arch = 0; samples = []
for code in codes:
    live = con.execute("SELECT annual_dec,total_return_pct,sharpe,mdd_dec,computed_at FROM fund_metric WHERE fcode=? AND period_days=365 AND formula_contract=? AND end_date<=?", (code, contract, mas)).fetchone()
    arch = con.execute("SELECT annual_dec,total_return_pct,sharpe,mdd_dec,computed_at,invalid_at FROM fund_metric_invalid WHERE fcode=? AND period_days=365 AND formula_contract=? AND computed_at<=? AND invalid_at>? AND end_date<=? ORDER BY computed_at DESC LIMIT 1", (code, contract, pub_at, pub_at, mas)).fetchone()
    if live and arch:
        a=(arch["annual_dec"],arch["total_return_pct"],arch["sharpe"],arch["mdd_dec"])
        b=(live["annual_dec"],live["total_return_pct"],live["sharpe"],live["mdd_dec"])
        if all((x is None and y is None) or (x is not None and y is not None and abs(float(x)-float(y))<=max(1e-9,abs(float(x))*1e-9)) for x,y in zip(a,b)):
            same += 1
        else:
            diff += 1
            if len(samples)<6: samples.append({"fcode":code,"published":a,"current":b,"pub_computed_at":arch["computed_at"],"cur_computed_at":live["computed_at"]})
    elif live: only_live += 1
    elif arch: only_arch += 1
out = {"publication_id":pub["publication_id"],"generation":pub["generation"],"published_at":pub_at,
       "metric_as_of":mas,"picks":len(codes),"period":365,
       "identical":same,"revised_after_publication":diff,"only_current":only_live,"only_archived":only_arch,
       "samples":samples}
print(json.dumps(out, ensure_ascii=False, default=str, indent=1))

