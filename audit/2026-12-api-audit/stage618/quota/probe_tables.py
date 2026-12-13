import json, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
for t in ("screen_pick", "publication", "screen_run"):
    cols = [r[1] for r in conn.execute("PRAGMA table_info(%s)" % t)]
    print(t, cols)
print("pick boards", [dict(r) for r in conn.execute(
    "SELECT board, COUNT(*) n FROM screen_pick WHERE run_id=? GROUP BY board ORDER BY n DESC",
    ("20261212T225733-screen-d8fcf4",))])
print("pub", [dict(r) for r in conn.execute(
    "SELECT * FROM publication ORDER BY created_at DESC LIMIT 3")])
print("run", [dict(r) for r in conn.execute(
    "SELECT run_id, status, published_count, l9_pass_count, formal_count, board_trim_json FROM screen_run WHERE run_id=?",
    ("20261212T225733-screen-d8fcf4",))])
print("passed", conn.execute(
    "SELECT COUNT(*) FROM screen_decision WHERE run_id=? AND passed=1",
    ("20261212T225733-screen-d8fcf4",)).fetchone()[0])
print("layers", [dict(r) for r in conn.execute(
    "SELECT layer_reached, COUNT(*) n FROM screen_decision WHERE run_id=? GROUP BY layer_reached ORDER BY n DESC",
    ("20261212T225733-screen-d8fcf4",))])
