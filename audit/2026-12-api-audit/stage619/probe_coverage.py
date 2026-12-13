"""Stage 6.19 / D-122 + D-123：用**新代码**在只读库上复核 strict 语义与日历阻断。

跑法（代码从 /src 只读挂载，库从命名卷只读挂载）：
  docker run --rm -v fundana-var:/app/var:ro -v <repo>:/src:ro -w /src \
    -e PYTHONPATH=/src --entrypoint python fundana:1.0.30 \
    -c "import runpy,sys; sys.argv=['x']; runpy.run_path('/src/audit/2026-12-api-audit/stage619/probe_coverage.py', run_name='__main__')"
"""
import json
import os
import sqlite3

import fundana
from fundana import config, coverage_policy as cp

ROOT = os.environ.get("PROBE_ROOT", "/app")
cfg = config.load_config(ROOT)
conn = sqlite3.connect("file:%s?mode=ro" % cfg.db_path, uri=True)
conn.row_factory = sqlite3.Row

out = {"code_version": fundana.__version__, "db": str(cfg.db_path), "days": {}}
for bd in ("2026-12-11", "2026-12-12", "2026-12-13"):
    rep = cp.evaluate_day(conn, cfg, bd)
    out["days"][bd] = {
        "calendar": rep.get("calendar"),
        "full_universe_size": rep.get("full_universe_size"),
        "due_n": (rep.get("due") or {}).get("den"),
        "due_cov": (rep.get("due") or {}).get("num"),
        "due_pct": (rep.get("due") or {}).get("pct"),
        "due_strict": rep.get("due_strict"),
        "strict_reasons": rep.get("due_strict_reasons"),
        "grace_not_due": rep.get("grace_not_due"),
        "full": rep.get("full"),
        "qualified": rep.get("qualified"),
        "blocked_by": rep.get("blocked_by"),
    }
print(json.dumps(out, ensure_ascii=False, indent=1))
