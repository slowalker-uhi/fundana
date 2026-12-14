import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
cols=[x[1] for x in c.execute("PRAGMA table_info(screen_decision)")]
print(cols)
for rid in ("20261212T225733-screen-d8fcf4","20261214T170125-screen-cd02fc"):
    r=c.execute("SELECT * FROM screen_decision WHERE run_id=? LIMIT 1",(rid,)).fetchone()
    print(rid, dict(r) if r else None)
