# -*- coding: utf-8 -*-
"""Stage 6.32：数据修复后的受控重筛（不 --force、不绕过覆盖率门禁）。

用已发布上下文同一业务日重建新 context，重新跑 cross_check + screen，
再把 screen_run 绑定到新 context；随后由 `python -m fundana publish --run-id` 走正常门禁。
"""
from __future__ import annotations

import json

from fundana import db, runcontext
from fundana.config import load_config
from fundana.daily import batch_id_for
from fundana.screen import engine as screen_engine
from fundana.validate import cross


def main() -> None:
    cfg = load_config()
    conn = db.connect(cfg)
    pub = conn.execute(
        "SELECT generation, run_id, publication_id, context_id FROM publication"
        " WHERE status='committed' ORDER BY generation DESC LIMIT 1").fetchone()
    if pub is None:
        raise SystemExit("no committed publication")
    old = runcontext.load_by_run(conn, pub["run_id"]) or {}
    business_date = str(old.get("business_date") or "")[:10]
    nav_as_of = str(old.get("nav_as_of") or "")[:10]
    if not business_date or not nav_as_of:
        raise SystemExit("latest published context missing dates")
    type_codes = cfg.get("universe", "types", default=["bond"])
    run_id = db.start_run(conn, "rescreen", cfg.config_hash, cfg.code_version,
                          notes=f"after repair/report-evidence; base_gen={pub['generation']}")
    ctx = runcontext.build(conn, cfg, run_id, nav_as_of, type_codes,
                           not_before=nav_as_of, refresh=True)
    as_of = ctx.get("nav_as_of") or nav_as_of
    screen_run = db.start_run(conn, "screen", cfg.config_hash, cfg.code_version,
                              notes="rescreen after data repair")
    batch_id = screen_engine.resolve_batch_id(conn, batch_id_for(as_of), cfg.config_hash)
    result = screen_engine.run_screen(conn, cfg, screen_run, business_date,
                                      cfg.get("risk", "formula_contract"),
                                      batch_id=batch_id, ctx=ctx)
    from fundana.cli import _write_freeze
    _write_freeze(cfg, conn, screen_run, as_of)
    db.finish_run(conn, screen_run, "success")
    runcontext.link_context(conn, ctx["context_id"], screen_run)
    cc = cross.check_daily(conn, business_date, cfg, run_id=run_id, nav_as_of=as_of)
    cross.attach_batch_screen_run(conn, run_id, screen_run, kind="daily")
    db.finish_run(conn, run_id, "success")
    print(json.dumps({
        "rescreen_run": run_id, "screen_run_id": screen_run, "context_id": ctx["context_id"],
        "business_date": business_date, "nav_as_of": as_of, "batch_id": batch_id,
        "cross_batch": cc.get("batch_id"), "cross_written": cc.get("written"),
        "universe": result.get("universe"), "formal": result.get("formal"),
        "published": result.get("published"),
        "boards": result.get("boards"),
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
