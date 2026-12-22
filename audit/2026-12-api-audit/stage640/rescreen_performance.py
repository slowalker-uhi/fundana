"""Stage 6.40 受控重筛：以当前已发布净值日重新建上下文并发布单一表现名单。

只运行在完成保护性备份并部署 1.8.8 之后。不修改历史 publication/screen_decision；
只新建一份 daily 上下文、一份 validation 批次和一份 screen_run，再由正常发布门禁提交。
"""
from __future__ import annotations

import argparse
import json
import sys

from fundana import coverage_policy, db, fundtypes, runcontext
from fundana.cli import _write_freeze
from fundana.config import load_config
from fundana.lock import DAILY_LOCK, Lease
from fundana.screen import performance
from fundana.validate import cross as cross_mod


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--business-date", default=None)
    args = ap.parse_args()
    cfg = load_config()
    conn = db.connect(cfg)
    lease = Lease(conn, DAILY_LOCK)
    try:
        lease.__enter__()
    except Exception as exc:                                  # noqa: BLE001
        print("[FAIL] 日更锁被占用：%s" % exc)
        return 1
    try:
        pub = conn.execute(
            "SELECT generation, publication_id, run_id, nav_as_of, metric_as_of"
            " FROM publication WHERE status='committed' ORDER BY generation DESC LIMIT 1"
        ).fetchone()
        if not pub:
            print("[FAIL] 无当前发布")
            return 1
        business_date = args.business_date or db.today_cn()
        formula = cfg.get("risk", "formula_contract", default="fundana-risk-2026.12.6")
        types = fundtypes.resolve(cfg=cfg)
        daily_run = db.start_run(conn, "daily", cfg.config_hash, cfg.code_version,
                                 notes="stage640_performance_rescreen")
        ctx = runcontext.build(conn, cfg, daily_run, business_date, types,
                               not_before=pub["nav_as_of"])
        ev = ctx.get("coverage_evidence") or {}
        if not ctx.get("nav_as_of") or not ev.get("qualified"):
            db.finish_run(conn, daily_run, "skipped",
                          notes="stage640_context_not_qualified: %s" % ev.get("blocked_by"))
            print(json.dumps({"status": "skipped", "daily_run": daily_run,
                              "nav_as_of": ctx.get("nav_as_of"),
                              "evidence_status": ev.get("status"),
                              "blocked_by": ev.get("blocked_by")}, ensure_ascii=False))
            return 2
        cc = cross_mod.check_daily(conn, business_date, cfg, run_id=daily_run,
                                   nav_as_of=ctx["nav_as_of"])
        if int(cc.get("written") or 0) <= 0:
            db.finish_run(conn, daily_run, "failed", notes="stage640_cross_empty")
            print(json.dumps({"status": "failed", "daily_run": daily_run,
                              "cross": cc}, ensure_ascii=False, default=str))
            return 3
        screen_run = db.start_run(conn, "screen", cfg.config_hash, cfg.code_version,
                                  notes="stage640_performance_v1")
        result = performance.run_performance_screen(
            conn, cfg, screen_run, business_date, formula, ctx=ctx)
        try:
            _write_freeze(cfg, conn, screen_run, ctx["nav_as_of"])
        except Exception as exc:                              # noqa: BLE001
            print("[WARN] freeze 写入失败（不影响门禁的核心证据）：%s" % exc, file=sys.stderr)
        runcontext.link_context(conn, ctx["context_id"], screen_run)
        cross_mod.attach_batch_screen_run(conn, daily_run, screen_run, kind="daily")
        db.finish_run(conn, screen_run, "success")
        db.finish_run(conn, daily_run, "success")
        print(json.dumps({
            "status": "ok", "business_date": business_date,
            "daily_run_id": daily_run, "screen_run_id": screen_run,
            "context_id": ctx["context_id"], "nav_as_of": ctx["nav_as_of"],
            "coverage_evidence_id": ev.get("evidence_id"),
            "cross_batch_id": cc.get("batch_id"), "cross_rows": cc.get("written"),
            "counts": {k: result.get(k) for k in
                       ("universe", "base_pass", "evaluated", "formal", "published")},
            "categories": result.get("categories"),
            "reason_counts": result.get("reason_counts"),
        }, ensure_ascii=False, indent=2, default=str))
        return 0
    finally:
        lease.__exit__(None, None, None)
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
