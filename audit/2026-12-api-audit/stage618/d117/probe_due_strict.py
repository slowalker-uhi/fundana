import sys, json, sqlite3
from pathlib import Path
sys.path.insert(0, "/src")
from fundana import coverage_policy, config
cfg = config.load_config(root=Path("/src"))
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
for d in ("2026-12-11", "2026-12-10"):
    out = coverage_policy.evaluate_day(conn, cfg, d)
    print(json.dumps({"date": d, "qualified": out["qualified"], "blocked_by": out["blocked_by"],
                      "due_strict": out.get("due_strict"), "due_attainment": out.get("due_attainment"),
                      "full_attainment": out.get("full_attainment"),
                      "due_universe_size": out.get("due_universe_size"),
                      "full_universe_size": out.get("full_universe_size")}, ensure_ascii=False))
