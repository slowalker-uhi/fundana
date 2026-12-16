"""DAILY-REPORT-01：每日业务数据更新报告（与正式 publication 身份分开）。

每次 daily 运行结束后生成当日报告：
  reports/daily/daily_update_<YYYY-MM-DD>.{json,md} + latest.{json,md}

* 有新的正式 publication 时 kind=formal_publication，报告引用新 generation；
* 只有净值/指标/筛选更新而正式榜未更新时 kind=data_update，标题明确写
  「当日数据/指标更新报告（正式榜未更新）」，绝不冒充正式 publication；
* 每个字段都来自本次真实查询，不补造日期/数值；重复执行覆盖当日同一份报告，
  不按日复制历史快照，不生成预测成员。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import db


def _one(conn, sql: str, args: tuple = ()) -> Any:
    try:
        row = conn.execute(sql, args).fetchone()
        return row[0] if row else None
    except Exception:                                         # noqa: BLE001
        return None


def _facts(conn, cfg, result: dict[str, Any] | None, business_date: str) -> dict[str, Any]:
    result = result or {}
    nav_date = result.get("nav_date") or _one(
        conn, "SELECT MAX(nav_date) FROM fund_nav_daily")
    nav_count = None
    if nav_date:
        nav_count = _one(conn, "SELECT COUNT(DISTINCT fcode) FROM fund_nav_daily"
                               " WHERE nav_date=? AND unit_nav IS NOT NULL", (str(nav_date),))
    metric_date = _one(conn, "SELECT MAX(as_of) FROM fund_metric_daily")
    metric_count = None
    if metric_date:
        metric_count = _one(conn, "SELECT COUNT(DISTINCT fcode) FROM fund_metric_daily"
                                  " WHERE as_of=?", (str(metric_date),))
    pub = None
    try:
        row = conn.execute(
            "SELECT publication_id, generation, nav_as_of, metric_as_of, created_at, run_id"
            " FROM publication WHERE status='committed' ORDER BY generation DESC LIMIT 1"
        ).fetchone()
        if row:
            pub = {k: row[k] for k in ("publication_id", "generation", "nav_as_of",
                                       "metric_as_of", "created_at", "run_id")}
    except Exception:                                         # noqa: BLE001
        pub = None
    screen = None
    try:
        row = conn.execute(
            "SELECT run_id, nav_as_of, metric_as_of, formal_count, locked_count,"
            " status, created_at FROM screen_run ORDER BY created_at DESC LIMIT 1"
        ).fetchone()
        if row:
            screen = {k: row[k] for k in ("run_id", "nav_as_of", "metric_as_of",
                                          "formal_count", "locked_count", "status",
                                          "created_at")}
            board_rows = conn.execute(
                "SELECT board, COUNT(*) AS n FROM screen_pick WHERE run_id=?"
                " GROUP BY board ORDER BY board", (screen["run_id"],)).fetchall()
            # DAILY-REPORT-01：完整 8 榜，空榜必须显式写 0，不能因缺少行而消失。
            boards = {"bond_stable": 0, "bond_enhanced": 0, "bond_core": 0,
                      "bond_core10": 0, "bond_long": 0, "bond_watch": 0,
                      "bond_locked": 0, "bond_rookie": 0}
            for r in board_rows:
                if r["board"] in boards:
                    boards[r["board"]] = int(r["n"])
            screen["boards"] = boards
    except Exception:                                         # noqa: BLE001
        screen = None
    hold = {"active": False, "reason": None}
    try:
        from .publish import hold as hold_mod
        st = hold_mod.status(conn)
        hold = {"active": bool(st.get("active")), "reason": st.get("reason"),
                "set_at": st.get("set_at")}
    except Exception:                                         # noqa: BLE001
        pass
    coverage = None
    try:
        from . import coverage_evidence
        coverage = coverage_evidence.latest_status(conn, cfg)
    except Exception:                                         # noqa: BLE001
        coverage = None
    gaps = {}
    try:
        if nav_date:
            gaps = {
                "open": _one(conn, "SELECT COUNT(*) FROM nav_gap_queue"
                                   " WHERE resolved_at IS NULL AND gap_date=?",
                             (str(nav_date),)),
                "resolved_today": _one(conn, "SELECT COUNT(*) FROM nav_gap_queue"
                                             " WHERE gap_date=? AND resolved_at IS NOT NULL",
                                       (str(nav_date),)),
            }
    except Exception:                                         # noqa: BLE001
        gaps = {}
    return {
        "business_date": business_date,
        "latest_nav_date": str(nav_date) if nav_date else None,
        "latest_nav_count": int(nav_count) if nav_count is not None else None,
        "current_metric_date": str(metric_date) if metric_date else None,
        "current_metric_count": int(metric_count) if metric_count is not None else None,
        "formal_publication": pub,
        "screen_latest": screen,
        "hold": hold,
        "coverage": {
            "status": (coverage or {}).get("status"),
            "nav_as_of": (coverage or {}).get("nav_as_of"),
            "full_88": (coverage or {}).get("full_88"),
            "due_97": (coverage or {}).get("due_97"),
            "blocked_by": (coverage or {}).get("blocked_by"),
        } if coverage else None,
        "gaps": gaps,
        "run": {"daily_run_id": result.get("daily_run_id"),
                "screen_run_id": result.get("run_id"),
                "context_id": result.get("context_id"),
                "status": result.get("status"),
                "reason": result.get("reason"), "as_of": result.get("as_of"),
                "generation": result.get("generation")},
    }


def _md(report: dict[str, Any]) -> str:
    f = report["facts"]
    pub = f.get("formal_publication") or {}
    cov = f.get("coverage") or {}
    due = cov.get("due_97") or {}
    full = cov.get("full_88") or {}
    lines = [
        "# Fundana 每日数据更新报告（%s）" % report["business_date"],
        "",
        "- 报告类型：**%s**" % ("正式榜单已更新" if report["kind"] == "formal_publication"
                                else "当日数据/指标更新（正式榜未更新）"),
        "- 生成时间：%s" % report["generated_at"],
        "- 最新可靠净值日：%s（%s 只）" % (f.get("latest_nav_date") or "未提供",
                                           f.get("latest_nav_count")),
        "- 当前指标日：%s（%s 只，按日截面）" % (f.get("current_metric_date") or "未提供",
                                                f.get("current_metric_count")),
        "- 正式榜单：generation %s · 净值日 %s · 指标日 %s · 发布时间 %s" % (
            pub.get("generation"), pub.get("nav_as_of"), pub.get("metric_as_of"),
            pub.get("created_at")),
        "- 覆盖：到期 %s/%s=%s%%；全量 %s/%s=%s%%（%s）" % (
            due.get("num"), due.get("den"), due.get("pct"),
            full.get("num"), full.get("den"), full.get("pct"), cov.get("status")),
        "- 更新状态：%s" % ("正式榜暂停更新（最新数据与指标照常刷新）"
                            if (f.get("hold") or {}).get("active") else "正常"),
        "- 本轮 daily：%s" % json.dumps(f.get("run") or {}, ensure_ascii=False),
        "",
        "## 当日变化",
        "",
    ]
    for line in report.get("changes") or ["无实质数据变化"]:
        lines.append("- " + line)
    lines += ["", "## 筛选快照（最新一轮）", ""]
    sc = f.get("screen_latest") or {}
    lines.append("- run=%s · nav_as_of=%s · metric_as_of=%s · boards=%s" % (
        sc.get("run_id"), sc.get("nav_as_of"), sc.get("metric_as_of"),
        json.dumps(sc.get("boards") or {}, ensure_ascii=False)))
    lines += ["", "> 本报告为数据/指标更新摘要，不是收益预测；正式榜单只在全部门通过时更新。", ""]
    return "\n".join(lines)


def _changes(prev: dict[str, Any] | None, facts: dict[str, Any]) -> list[str]:
    if not prev:
        return ["首次生成每日更新报告"]
    out = []
    p = prev.get("facts") or {}
    if p.get("latest_nav_date") != facts.get("latest_nav_date"):
        out.append("最新可靠净值日 %s → %s（%s 只）" % (
            p.get("latest_nav_date"), facts.get("latest_nav_date"),
            facts.get("latest_nav_count")))
    elif p.get("latest_nav_count") != facts.get("latest_nav_count"):
        out.append("最新净值日 %s 的基金数 %s → %s" % (
            facts.get("latest_nav_date"), p.get("latest_nav_count"),
            facts.get("latest_nav_count")))
    if p.get("current_metric_date") != facts.get("current_metric_date"):
        out.append("当前指标日 %s → %s（%s 只）" % (
            p.get("current_metric_date"), facts.get("current_metric_date"),
            facts.get("current_metric_count")))
    pp = (p.get("formal_publication") or {}).get("generation")
    fp = (facts.get("formal_publication") or {}).get("generation")
    if pp != fp:
        out.append("正式榜单 generation %s → %s（净值日 %s / 指标日 %s）" % (
            pp, fp, (facts.get("formal_publication") or {}).get("nav_as_of"),
            (facts.get("formal_publication") or {}).get("metric_as_of")))
    if not out:
        out.append("无实质变化（数据日/指标日/正式榜单版本均未变）")
    return out


def latest_path(cfg) -> Path:
    return Path(cfg.report_root) / "daily" / "latest.json"


def load_latest(cfg) -> dict[str, Any] | None:
    p = latest_path(cfg)
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def generate(cfg, conn, *, business_date: str | None = None,
             result: dict[str, Any] | None = None) -> dict[str, Any]:
    business_date = business_date or db.today_cn()
    root = Path(cfg.report_root) / "daily"
    root.mkdir(parents=True, exist_ok=True)
    prev = load_latest(cfg) if (load_latest(cfg) or {}).get("business_date") == business_date else None
    # 旧版报告把 screen run 当 daily run（缺 daily_run_id）；同业务日重新生成时
    # 不拿这份旧身份做“无变化”对照，避免修好运行身份后仍被旧记录压成无变化。
    if prev is not None and not ((prev.get("facts") or {}).get("run") or {}).get("daily_run_id"):
        prev = None
    facts = _facts(conn, cfg, result, business_date)
    pub = facts.get("formal_publication") or {}
    new_pub = bool(result and result.get("generation")) or (
        prev is not None and (prev.get("facts") or {}).get("formal_publication", {}).get(
            "generation") != pub.get("generation"))
    if prev is None and pub.get("created_at"):
        new_pub = str(pub.get("created_at"))[:10] == business_date
    report = {
        "schema": "daily-data-report-v1",
        "kind": "formal_publication" if new_pub else "data_update",
        "business_date": business_date,
        "generated_at": db.now_iso(),
        "facts": facts,
        "changes": _changes(prev, facts),
        "note": ("本报告不是收益预测；正式榜单只在全部门通过时更新。"
                 "当日数据/指标更新报告与正式 publication 身份独立。"),
    }
    text = _md(report)
    (root / ("daily_update_%s.json" % business_date)).write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (root / ("daily_update_%s.md" % business_date)).write_text(text, encoding="utf-8")
    latest_path(cfg).write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                encoding="utf-8")
    (root / "latest.md").write_text(text, encoding="utf-8")
    return report
