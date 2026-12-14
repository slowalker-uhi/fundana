import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
q1 = c.execute("SELECT COUNT(*) n, SUM(CASE WHEN sortino IS NOT NULL THEN 1 ELSE 0 END) s, SUM(CASE WHEN raw_sortino IS NOT NULL THEN 1 ELSE 0 END) rs FROM fund_metric_daily WHERE as_of='2026-12-11' AND period_days=365").fetchone()
print("daily 12-11 365:", dict(q1))
q2 = c.execute("SELECT COUNT(*) n FROM fund_metric WHERE period_days=365").fetchone()
print("fund_metric 365:", dict(q2))
# screen_pick 对比：gen102 的 board 规模（从 publication rankings 读？用 screening_snapshot）
cols=[x[1] for x in c.execute("PRAGMA table_info(screening_snapshot)")]
print(cols)
rows=c.execute("SELECT board, COUNT(*) n FROM screening_snapshot WHERE run_id='20261212T225733-screen-d8fcf4' GROUP BY board").fetchall()
print("gen102:", [dict(r) for r in rows])
# 本次 run 的 base gate 通过者里，三项动态阈值各有多少人过
rid="20261214T170125-screen-cd02fc"
d = c.execute("SELECT decision, COUNT(*) n FROM screen_decision WHERE run_id=? GROUP BY decision",(rid,)).fetchall()
print("decisions:", [dict(x) for x in d])
