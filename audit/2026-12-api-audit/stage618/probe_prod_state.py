import json, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
cols = [r[1] for r in conn.execute("PRAGMA table_info(run)")]
print(json.dumps({"run_cols": cols}))
sel = ",".join([c for c in ("run_id","mode","started_at","finished_at","status","outcome","detail","exit_note") if c in cols])
rows = [dict(r) for r in conn.execute("SELECT %s FROM run ORDER BY started_at DESC LIMIT 6" % sel)]
pub = [dict(r) for r in conn.execute("SELECT publication_id, generation, created_at, nav_as_of, metric_as_of, coverage_pct FROM publication ORDER BY generation DESC LIMIT 2")]
tabs = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('publication_metric_snapshot','board_quota_shadow','fund_fee_term','fund_share_family')")]
print(json.dumps({"runs": rows, "pub": pub, "new_tables": tabs}, ensure_ascii=False, default=str))
