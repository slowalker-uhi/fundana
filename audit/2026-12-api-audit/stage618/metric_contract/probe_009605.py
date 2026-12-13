
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
pub_at = "2026-12-12T22:58:33+08:00"; mas="2026-12-11"; contract="fundana-risk-2026.12.1"
rows=[]
for p in (180,365,730,1095,1460,1825):
    live = con.execute("SELECT total_return_pct,annual_dec,computed_at FROM fund_metric WHERE fcode='009605' AND period_days=? AND formula_contract=? AND end_date<=?", (p,contract,mas)).fetchone()
    arch = con.execute("SELECT total_return_pct,annual_dec,computed_at,invalid_at FROM fund_metric_invalid WHERE fcode='009605' AND period_days=? AND formula_contract=? AND computed_at<=? AND invalid_at>? AND end_date<=? ORDER BY computed_at DESC LIMIT 1", (p,contract,pub_at,pub_at,mas)).fetchone()
    rows.append({"period":p,
                 "published_annual_pct": None if not arch else round(arch["annual_dec"]*100,4),
                 "current_annual_pct": None if not live else round(live["annual_dec"]*100,4),
                 "published_ret_pct": None if not arch else round(arch["total_return_pct"],4),
                 "current_ret_pct": None if not live else round(live["total_return_pct"],4)})
# 全库口径漂移
q = con.execute("""SELECT COUNT(*) FROM fund_metric m JOIN fund_metric_invalid i
  ON i.fcode=m.fcode AND i.period_days=m.period_days AND i.formula_contract=m.formula_contract
  WHERE m.formula_contract=? AND i.computed_at<=? AND i.invalid_at>? AND m.computed_at>? AND i.annual_dec IS NOT NULL AND m.annual_dec IS NOT NULL""",
 (contract,pub_at,pub_at,pub_at)).fetchone()[0]
big = con.execute("""SELECT COUNT(*) FROM fund_metric m JOIN fund_metric_invalid i
  ON i.fcode=m.fcode AND i.period_days=m.period_days AND i.formula_contract=m.formula_contract
  WHERE m.formula_contract=? AND i.computed_at<=? AND i.invalid_at>? AND m.computed_at>? AND i.annual_dec IS NOT NULL AND m.annual_dec IS NOT NULL
  AND ABS(m.annual_dec - i.annual_dec) > 0.005""", (contract,pub_at,pub_at,pub_at)).fetchone()[0]
print(json.dumps({"fund":"009605","windows":rows,"universe_compared_rows":q,"rows_annual_shift_gt_0_5pp":big}, ensure_ascii=False, indent=1))

