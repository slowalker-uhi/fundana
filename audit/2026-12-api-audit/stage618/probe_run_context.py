import json, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
cols = [r[1] for r in conn.execute("PRAGMA table_info(run_context)")]
rows = [dict(r) for r in conn.execute("SELECT * FROM run_context ORDER BY created_at DESC LIMIT 2")]
out = []
for r in rows:
    out.append({k: (str(r[k])[:600] if isinstance(r[k], str) else r[k]) for k in r})
print(json.dumps({"cols": cols, "rows": out}, ensure_ascii=False, default=str))
