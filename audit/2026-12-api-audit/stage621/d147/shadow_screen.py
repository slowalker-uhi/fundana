"""Stage 6.21 D-147 影子筛选：在备份库副本上用 raw（或 capped）分位口径重跑 screen，不改生产。

用法：python shadow_screen.py <scratch_root> <business_date> <batch_id> [raw|capped]
输出：<scratch_root>/d147_shadow_<basis>.json
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT))

from fundana import config as cfgmod, db
from fundana.screen import engine as E, thresholds as T


def main() -> int:
    scratch = Path(sys.argv[1]).resolve()
    business_date = sys.argv[2]
    batch_id = sys.argv[3]
    basis = sys.argv[4] if len(sys.argv) > 4 else "raw"
    T.RATIO_BASIS = basis
    cfg = cfgmod.load_config()
    cfg.root = scratch
    for sub in ("var/freeze", "var/state", "reports"):
        (scratch / sub).mkdir(parents=True, exist_ok=True)
    conn = db.connect(cfg)
    run_id = db.start_run(conn, "screen", cfg.config_hash, cfg.code_version,
                          notes="stage621 shadow basis=%s" % basis)
    formula = "fundana-risk-2026.12.1"
    try:
        E.run_screen(conn, cfg, run_id, business_date, formula, batch_id=batch_id)
        db.finish_run(conn, run_id, "success")
    except Exception as exc:  # noqa: BLE001
        db.finish_run(conn, run_id, "failed", error=str(exc)[:500])
        raise
    picks = E.board_picks(conn, run_id)
    th_rows = []
    try:
        for r in conn.execute(
                "SELECT scope, metric, enter_value, exit_value, n, quantile"
                " FROM screen_threshold WHERE batch_id=?"
                " AND metric IN ('sortino_min','sharpe_min','calmar_min')"
                " ORDER BY scope, metric", (batch_id,)):
            th_rows.append({k: r[k] for k in r.keys()})
    except Exception as exc:  # noqa: BLE001
        th_rows = [{"error": str(exc)[:200]}]
    out = {"run_id": run_id, "basis": basis, "business_date": business_date,
           "batch_id": batch_id, "board_sizes": {b: len(v) for b, v in picks.items()},
           "boards": picks, "thresholds": th_rows}
    dest = scratch / ("d147_shadow_%s.json" % basis)
    dest.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: out[k] for k in ("run_id", "basis", "board_sizes")},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
