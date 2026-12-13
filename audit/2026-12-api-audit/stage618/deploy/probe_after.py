"""Stage 6.18 部署后只读核查（容器内跑 1.0.30）。

用法：docker exec -i fundana-api python - < probe_after.py

"""
import json
import sqlite3
from pathlib import Path

DB = "file:/app/var/db/fundana.db?mode=ro"
conn = sqlite3.connect(DB, uri=True)
conn.row_factory = sqlite3.Row

def one(sql, args=()):
    return conn.execute(sql, args).fetchone()

out = {}
out["tables"] = one("SELECT COUNT(*) c FROM sqlite_master WHERE type='table'")["c"]
out["schema_version"] = one("SELECT version FROM schema_migration ORDER BY version DESC LIMIT 1")["version"]
rows = conn.execute("SELECT version FROM schema_migration ORDER BY version DESC LIMIT 8").fetchall()
out["recent_migrations"] = [r[0] for r in rows]
for name in ("publication_metric_snapshot", "board_quota_shadow", "fund_fee_term",
             "fund_share_family", "fund_holding_bond_identity", "fund_holding_disclosure"):
    try:
        out["rows_" + name] = one("SELECT COUNT(*) c FROM %s" % name)["c"]
    except sqlite3.Error as exc:
        out["rows_" + name] = "missing: %s" % exc
pub = one("SELECT * FROM publication ORDER BY created_at DESC LIMIT 1")
if pub is not None:
    out["publication"] = {k: pub[k] for k in pub.keys()}
run = one("SELECT run_id, mode, status, started_at, finished_at, notes FROM run WHERE mode='daily' ORDER BY started_at DESC LIMIT 1")
out["last_daily_run"] = {k: run[k] for k in run.keys()} if run is not None else None
cover = one("SELECT * FROM screen_run_coverage_projection ORDER BY written_at DESC LIMIT 1")
out["coverage_projection_keys"] = list(cover.keys()) if cover is not None else None
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
