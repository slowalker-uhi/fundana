import json, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
tabs = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND (name LIKE '%evidence%' OR name LIKE '%assurance%' OR name LIKE '%validation%')")]
print("tables", tabs)
row = conn.execute("SELECT * FROM screen_run_coverage_projection WHERE run_id='20261212T225733-screen-d8fcf4'").fetchone()
if row:
    prov = row["provenance_json"]
    print("prov len", len(prov or ""))
    print((prov or "")[:600])
