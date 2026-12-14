import sqlite3, json, sys
sys.path.insert(0, "/app")
from fundana import config as cfg_mod, db
cfg = cfg_mod.load_config()
conn = db.connect(cfg)
out = {}
for row in conn.execute("SELECT formula_contract, COUNT(*) n, MIN(end_date) mn, MAX(end_date) mx FROM fund_metric GROUP BY formula_contract"):
    out.setdefault("contracts", []).append(dict(row))
for row in conn.execute("SELECT return_evidence, COUNT(*) n FROM fund_metric GROUP BY return_evidence"):
    out.setdefault("evidence", []).append(dict(row))
out["unconfirmed_gt0"] = conn.execute("SELECT COUNT(*) FROM fund_metric WHERE COALESCE(unconfirmed_steps,0)>0").fetchone()[0]
out["calc_sha_null"] = conn.execute("SELECT COUNT(*) FROM fund_metric WHERE calc_sha IS NULL").fetchone()[0]
out["nav_step_evidence"] = conn.execute("SELECT COUNT(*) FROM nav_step_evidence").fetchone()[0]
out["step_class"] = [dict(r) for r in conn.execute("SELECT step_class, decision, COUNT(*) n FROM nav_step_evidence GROUP BY step_class, decision ORDER BY n DESC LIMIT 12")]
out["daily_raw_nonnull"] = conn.execute("SELECT COUNT(*) FROM fund_metric_daily WHERE raw_sharpe IS NOT NULL").fetchone()[0]
out["daily_rows"] = conn.execute("SELECT COUNT(*) FROM fund_metric_daily").fetchone()[0]
out["snapshot_rows"] = conn.execute("SELECT COUNT(*) FROM publication_metric_snapshot").fetchone()[0]
out["assessment_rows"] = conn.execute("SELECT COUNT(*) FROM publication_metric_assessment").fetchone()[0]
out["snapshot_written_null"] = conn.execute("SELECT COUNT(*) FROM publication_metric_snapshot WHERE written_at IS NULL").fetchone()[0]
print(json.dumps(out, ensure_ascii=False, indent=1))