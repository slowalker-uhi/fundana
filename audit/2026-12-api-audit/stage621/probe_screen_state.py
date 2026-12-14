import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
tabs = [r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE '%screen%' OR name LIKE '%board%'")]
print(tabs)
rid = "20261214T170125-screen-cd02fc"
for t in tabs:
    cols=[x[1] for x in c.execute(f"PRAGMA table_info({t})")]
    if "run_id" in cols and "board" in cols:
        rows=c.execute(f"SELECT board, COUNT(*) n FROM {t} WHERE run_id=? GROUP BY board ORDER BY n DESC",(rid,)).fetchall()
        print(t,[dict(x) for x in rows][:16])
r=c.execute("SELECT universe_count, base_pass_count, formal_count, locked_count, l9_pass_count, published_count, config_hash, screen_contract, ranking_profile, status FROM screen_run WHERE run_id=?",(rid,)).fetchone()
print(dict(r))
