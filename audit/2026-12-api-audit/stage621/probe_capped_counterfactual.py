import json, sys
sys.path.insert(0, "/app")
from fundana import config as cfg_mod, db
from fundana.screen import engine as E
from fundana.screen import thresholds as T
T.RATIO_BASIS = "capped"
cfg = cfg_mod.load_config()
conn = db.connect(cfg)
run_id = db.start_run(conn, "screen", getattr(cfg, "config_hash", "s621") or "s621", cfg.code_version, notes="s621 capped counterfactual")
print("run", run_id)
out = E.run_screen(conn, cfg, run_id, "2026-12-11", "fundana-risk-2026.12.2", batch_id="s621capped")
keys = [k for k in out if k in ("boards","board_sizes","base_pass_count","universe_count","formal_count")]
print(json.dumps({k: out[k] for k in keys}, ensure_ascii=False)[:1500])
