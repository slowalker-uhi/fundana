import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
r = c.execute("SELECT run_id, mode, status, started_at, finished_at, notes FROM run ORDER BY started_at DESC LIMIT 3").fetchall()
print([dict(x) for x in r])
rid = [x["run_id"] for x in r if x["mode"]=="daily"][0]
print("daily", rid)
s = c.execute("SELECT run_id, status, business_date, universe_count, base_pass_count, formal_count, locked_count, batch_id, coverage_pct FROM screen_run ORDER BY created_at DESC LIMIT 3").fetchall()
print([dict(x) for x in s])
for x in s:
    picks = c.execute("SELECT board, COUNT(*) n FROM screen_pick WHERE run_id=? GROUP BY board ORDER BY n DESC", (x["run_id"],)).fetchall()
    print(x["run_id"], [dict(p) for p in picks])
