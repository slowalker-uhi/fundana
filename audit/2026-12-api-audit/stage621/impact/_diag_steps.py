from __future__ import annotations
import sqlite3, sys
from pathlib import Path
from fundana.metrics import engine

class Cfg:
    def __init__(self, root: Path):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False}}
        self.db_path = root / "unused.db"; self.raw_dir = root / "raw"
        self.report_root = root / "reports"; self.freeze_dir = root / "freeze"
        self.code_version = "6.21.0"
    def get(self, *a, default=None): return default

db = Path("backups/20261214T095215-pre-1.0.32/fundana.db").resolve()
conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True); conn.row_factory = sqlite3.Row
cfg = Cfg(Path(".").resolve())
periods = {int(x) for x in sys.argv[1].split(",")} if len(sys.argv) > 1 else {365}
for fcode in sys.argv[2:] or ["002924"]:
    out = engine.compute_fund(conn, cfg, fcode, "2026-12-12", dry_run=True)
    print("==", fcode)
    for period, d in sorted((out.get("dry") or {}).items()):
        if period not in periods:
            continue
        print("  ", period, "annual=", d.get("annual_dec"), "reasons=", d.get("undefined_reasons"))
        for e in (d.get("step_evidence") or []):
            print("     ", e.get("prev_date"), e.get("nav_date"), e.get("step_class"), e.get("decision"), e.get("reason"),
                  "ratio=%.6f" % (e.get("ratio") or 0), "level=", e.get("level_pct"), "growth=", e.get("growth_pct"))
