import json, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
notes = [dict(r) for r in conn.execute("SELECT run_id, mode, status, notes, abandon_reason FROM run WHERE started_at >= '2026-12-12T23:00' ORDER BY started_at")]
tabs = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND (name LIKE '%gate%' OR name LIKE '%coverage%' OR name LIKE '%skip%')")]
print(json.dumps({"runs": notes, "tables": tabs}, ensure_ascii=False, default=str)[:4000])
