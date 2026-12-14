import json, sys
sys.path.insert(0, "/app")
from fundana import config as cfg_mod, db
from fundana.screen import engine as E
cfg = cfg_mod.load_config()
conn = db.connect(cfg)
run_id = db.start_run(conn, "screen", getattr(cfg, "config_hash", "s621") or "s621", cfg.code_version, notes="reuse v11 batch")
out = E.run_screen(conn, cfg, run_id, "2026-12-11", "fundana-risk-2026.12.2", batch_id="daily-2026-12-11-v11")
print("run", run_id)
print(json.dumps(out.get("boards", {}), ensure_ascii=False))
print("formal", out.get("formal_count"), "base", out.get("base_pass_count"))
