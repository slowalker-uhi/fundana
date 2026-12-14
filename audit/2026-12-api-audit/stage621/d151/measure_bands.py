import sqlite3, json
c = sqlite3.connect(r"file:C:/Users/nick/Documents/fund/fund/.tmp/shadow621/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
q1 = c.execute("SELECT COUNT(*) n FROM fund_fee_tier WHERE kind='redemption' AND days_lo IS NULL AND days_hi IS NULL").fetchone()["n"]
q2 = c.execute("SELECT COUNT(DISTINCT fcode) n FROM fund_fee_tier WHERE kind='redemption' AND days_lo IS NULL AND days_hi IS NULL").fetchone()["n"]
q3 = c.execute("SELECT COUNT(DISTINCT fcode) n FROM fund_fee_tier WHERE kind='redemption' AND ((days_lo IS NULL) != (days_hi IS NULL))").fetchone()["n"]
q4 = c.execute("SELECT COUNT(*) n FROM fund_fee_tier WHERE kind='redemption'").fetchone()["n"]
# 只被双边 NULL 档支配的基金：所有赎回档都 band_known=False
rows = c.execute("""SELECT fcode, SUM(CASE WHEN days_lo IS NULL AND days_hi IS NULL THEN 1 ELSE 0 END) b,
 SUM(1) t FROM fund_fee_tier WHERE kind='redemption' GROUP BY fcode""").fetchall()
only_unknown = sum(1 for r in rows if r["b"] == r["t"])
print(json.dumps({"redemption_rows": q4, "both_null_rows": q1, "funds_with_both_null": q2,
                  "funds_with_one_sided_null": q3, "funds_only_unknown_bands": only_unknown}))
