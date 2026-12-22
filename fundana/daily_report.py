"""STATUS-REPORT-01 / DAILY-REPORT-01：每日业务更新报告（与正式 publication 身份分开）。

每轮 daily 结束（在日更锁内）生成一份**本轮**报告：
  reports/daily/runs/<run_key>.{json,md}         本轮不可变修订（按运行标识，不按日覆盖）
  reports/daily/daily_update_<YYYY-MM-DD>.{json,md}  该业务日最新可信修订（兼容旧路径）
  reports/daily/latest.{json,md}                 全局最新可信修订（单调不回退）

规则（Stage 6.26）：
* 报告记录真实运行身份：早退路径 daily_run_id 是本轮 daily run，screen_run_id 为
  本轮 screen run（没有就是 null），绝不复用旧成功 run 参数或把 daily run 当 screen run；
* 数据日来自本轮结果/库内事实，指标日只认本轮实际刷新过的那一天，不拿未过滤 MAX 冒充；
* 报告类型只认本轮真实发布（result.generation 且 status=ok）：早退但覆盖不足 = 正式榜
  待更新，不是"正式榜单已更新"；正式 publication 与 research screen 快照分开；
* 变化只与上一份**可信**报告比较：同业务日更早修订、或上一业务日/更早的最新修订；
  榜单进出只比较两个真实 committed publication 的正式快照；
* 写入用临时文件 + os.replace 原子替换，latest 带单调保护，慢的旧 run 不能覆盖新报告。
"""
from __future__ import annotations

import json
import math
import os
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from . import db

SCHEMA = "daily-data-report-v2"
PERFORMANCE_CONTRACT_PREFIX = "screen-bond-v13-performance"
BOARDS = ("bond_stable", "bond_enhanced", "bond_core", "bond_core10",
          "bond_long", "bond_watch", "bond_locked", "bond_rookie")
BOARD_LABELS = {
    "bond_stable": "稳健", "bond_enhanced": "增强", "bond_core": "核心",
    "bond_core10": "核心10", "bond_long": "长期", "bond_watch": "观察",
    "bond_locked": "持有期受限", "bond_rookie": "新锐",
}
STATE_LABELS = {
    "formal_updated": "正式榜单已更新",
    "formal_unchanged": "正式榜单未变（无实质变化）",
    "blocked": "正式榜待更新（本轮未达发布门槛）",
    "waiting": "等待披露（正式榜未更新）",
    "held": "人工暂停正式发布（数据/指标照常更新）",
    "failed": "本轮技术失败",
    "data_updated": "数据/指标已更新（正式榜未发布）",
    "unknown": "状态未知",
}
_WRITE_LOCK = threading.RLock()


def _one(conn, sql: str, args: tuple = ()) -> Any:
    try:
        row = conn.execute(sql, args).fetchone()
        return row[0] if row else None
    except Exception:                                         # noqa: BLE001
        return None


def _iso_key(value: Any) -> Any:
    """把时间串转成可比较的时间对象；失败退回字符串（保证单调比较不抛异常）。"""
    if not value:
        return None
    try:
        return db.parse_ts(str(value))
    except Exception:                                         # noqa: BLE001
        return str(value)


def _newer(a: Any, b: Any) -> bool:
    """a 是否晚于 b（None 视为最早）。"""
    ka, kb = _iso_key(a), _iso_key(b)
    if kb is None:
        return ka is not None
    if ka is None:
        return False
    try:
        return ka > kb
    except Exception:                                         # noqa: BLE001
        return str(ka) > str(kb)


def _business_status(result: dict[str, Any] | None, hold: dict[str, Any] | None,
                     coverage: dict[str, Any] | None) -> dict[str, Any]:
    """把本轮结果/暂停/覆盖事实翻译成用户可读的单一状态（不再只看 hold）。"""
    result = result or {}
    st = str(result.get("status") or "unknown")
    reason = result.get("reason")
    stage = result.get("stage")
    cov = coverage or {}
    held = bool((hold or {}).get("active"))
    blocked_by = result.get("blocked_by") or cov.get("blocked_by") or reason
    if st == "failed":
        return {"state": "failed", "label": STATE_LABELS["failed"],
                "blocked_by": stage or reason or "run_failed"}
    if held or st == "held":
        return {"state": "held", "label": STATE_LABELS["held"],
                "blocked_by": (hold or {}).get("reason") or "publish_hold"}
    if st == "ok" and result.get("generation"):
        return {"state": "formal_updated", "label": STATE_LABELS["formal_updated"],
                "blocked_by": None}
    if st == "ok":
        return {"state": "data_updated", "label": STATE_LABELS["data_updated"],
                "blocked_by": None}
    if st == "deferred_pending_disclosure" or (
            st == "controlled_skip"
            and reason in ("coverage_below_publish_threshold", "unverified_snapshot_label")):
        # 2026.12.5：本轮自身的原因是首要依据；coverage 的 blocked_by 往往只是早退的
        # 后果（未建上下文 → coverage_evidence_missing），不能盖过真实原因
        # （例如 unverified_snapshot_label 被显示成 coverage_evidence_missing）。
        return {"state": "blocked", "label": STATE_LABELS["blocked"],
                "blocked_by": result.get("blocked_by") or reason or cov.get("blocked_by") or st}
    if st == "controlled_skip":
        if reason == "no_material_change":
            return {"state": "formal_unchanged",
                    "label": STATE_LABELS["formal_unchanged"], "blocked_by": None}
        return {"state": "waiting", "label": STATE_LABELS["waiting"],
                "blocked_by": result.get("blocked_by") or reason or cov.get("blocked_by") or st}
    if st == "locked_out":
        return {"state": "unknown", "label": "未运行（日更锁被占用）",
                "blocked_by": "lock_held"}
    if stats_cov_unqualified(cov):
        return {"state": "blocked", "label": STATE_LABELS["blocked"],
                "blocked_by": blocked_by or cov.get("status")}
    return {"state": "unknown", "label": STATE_LABELS["unknown"],
            "blocked_by": blocked_by}


def stats_cov_unqualified(cov: dict[str, Any]) -> bool:
    status = cov.get("status")
    return bool(status) and status != "qualified" and not cov.get("qualified")


def _screen_of_run(conn, run_id: str | None) -> dict[str, Any] | None:
    """只读本轮自己的 screen run；没有就是 None（绝不拿旧 screen 冒充本轮）。"""
    if not run_id:
        return None
    try:
        row = conn.execute(
            "SELECT run_id, nav_as_of, metric_as_of, formal_count, locked_count,"
            " status, created_at, screen_contract FROM screen_run WHERE run_id=?",
            (str(run_id),)).fetchone()
    except Exception:                                         # noqa: BLE001
        return None
    if not row:
        return None
    screen = {k: row[k] for k in ("run_id", "nav_as_of", "metric_as_of",
                                  "formal_count", "locked_count", "status",
                                  "created_at", "screen_contract")}
    boards = {b: 0 for b in BOARDS}
    try:
        for r in conn.execute(
                "SELECT board, COUNT(*) AS n FROM screen_pick WHERE run_id=?"
                " GROUP BY board", (screen["run_id"],)).fetchall():
            if r["board"] in boards:
                boards[r["board"]] = int(r["n"])
        screen["boards"] = boards
    except Exception:                                         # noqa: BLE001
        screen["boards"] = None
    return screen


def _pub_current(conn) -> dict[str, Any] | None:
    try:
        row = conn.execute(
            "SELECT publication_id, generation, nav_as_of, metric_as_of, created_at, run_id"
            " FROM publication WHERE status='committed' ORDER BY generation DESC LIMIT 1"
        ).fetchone()
        if row:
            return {k: row[k] for k in ("publication_id", "generation", "nav_as_of",
                                        "metric_as_of", "created_at", "run_id")}
    except Exception:                                         # noqa: BLE001
        pass
    return None


def _hold(conn) -> dict[str, Any]:
    hold = {"active": False, "reason": None}
    try:
        from .publish import hold as hold_mod
        st = hold_mod.status(conn)
        hold = {"active": bool(st.get("active")), "reason": st.get("reason"),
                "set_at": st.get("set_at")}
    except Exception:                                         # noqa: BLE001
        pass
    return hold


def _coverage(conn, cfg, context_id: str | None = None) -> dict[str, Any] | None:
    try:
        from . import coverage_evidence
        if context_id:
            # 报告必须绑定本轮 context，不能读取“最新 daily 轮”的覆盖证据；
            # 否则历史 run 的报告会被后一轮运行污染（Stage 6.27 #r5 的实际错配）。
            row = conn.execute(
                "SELECT context_id, run_id, business_date, nav_as_of, metric_as_of,"
                " coverage_as_of, coverage_evidence_json FROM run_context_v2 WHERE context_id=?",
                (context_id,)).fetchone()
            if not row:
                # 2026.12.5：明确指定但查不到的 context 绝不回退到“最近一次合格”——
                # 那会把别轮运行的成功结论算到自己头上（r5 错配的同类根因）。
                return None
            if row:
                ev = json.loads(row["coverage_evidence_json"]) if row["coverage_evidence_json"] else {}
                pub = conn.execute("SELECT generation FROM publication WHERE status='committed'"
                                   " ORDER BY generation DESC LIMIT 1").fetchone()
                return {
                    "status": ev.get("status"), "qualified": ev.get("qualified"),
                    "nav_as_of": row["nav_as_of"], "coverage_as_of": row["coverage_as_of"] or row["nav_as_of"],
                    "target_nav_date": ev.get("target_nav_date") or row["nav_as_of"],
                    "basis": ev.get("basis"), "blocked_by": ev.get("blocked_by") or [],
                    "run_id": row["run_id"], "context_id": row["context_id"],
                    "generation": pub["generation"] if pub else None,
                    "full_88": ev.get("full_88"), "due_97": ev.get("due_97"),
                    "due_strict_97": ev.get("due_strict_97"),
                    "due_evidence_mix": ev.get("due_evidence_mix") or {},
                    "note": ev.get("note"),
                }
        cov = coverage_evidence.latest_status(conn, cfg) or {}
    except Exception:                                         # noqa: BLE001
        return None
    return {
        "status": cov.get("status"), "qualified": cov.get("qualified"),
        "nav_as_of": cov.get("nav_as_of"), "coverage_as_of": cov.get("coverage_as_of"),
        "target_nav_date": cov.get("target_nav_date"),
        "basis": cov.get("basis"), "blocked_by": cov.get("blocked_by"),
        "run_id": cov.get("run_id"), "context_id": cov.get("context_id"),
        "generation": cov.get("generation"),
        "full_88": cov.get("full_88"), "due_97": cov.get("due_97"),
        "due_strict_97": cov.get("due_strict_97"),
        "due_evidence_mix": cov.get("due_evidence_mix") or {},
        "note": cov.get("note"),
    }


def _gap_recovery(stages: list | None) -> dict[str, Any] | None:
    rec = None
    for st in stages or []:
        if isinstance(st, dict) and st.get("stage") == "gap_recovery":
            rec = st
    if rec is None:
        return None
    return {k: rec.get(k) for k in
            ("target_date", "enqueued", "attempted", "resolved", "still_missing",
             "fetch_failed", "by_state", "budget", "broker_target")}


def _metric_of_run(conn, cfg, result: dict[str, Any],
                   stages: list | None) -> dict[str, Any]:
    """本轮指标日只认本轮受控刷新（result.as_of 或 metrics_current stage）。

    2026.12.5 修复：旧签名缺 cfg，`cfg.get(...)` 的 NameError 被宽泛 except 吞掉，
    回退到不按契约/周期/有值过滤的计数（8,924 条记录被说成 8,924 只有效指标）。
    现在同时给出“记录数 / 至少一个周期有值 / 近1年有值 / 近1年实际截止同日”。
    """
    metric_date = result.get("as_of")
    if not metric_date:
        for st in stages or []:
            if (isinstance(st, dict) and st.get("stage") == "metrics_current"
                    and st.get("as_of")):
                metric_date = st.get("as_of")
                break
    metric_date = str(metric_date) if metric_date else None
    if not metric_date and result.get("context_id"):
        row = conn.execute("SELECT metric_as_of, nav_as_of FROM run_context_v2 WHERE context_id=?",
                           (result.get("context_id"),)).fetchone()
        if row:
            metric_date = str(row["metric_as_of"] or row["nav_as_of"] or "") or None
    out: dict[str, Any] = {"metric_date": metric_date, "record_count": None,
                           "any_period_count": None, "one_year_count": None,
                           "one_year_as_of_count": None, "one_year_stale_count": None,
                           "contract": None}
    if not metric_date:
        return out
    try:
        contract = cfg.get("risk", "formula_contract", default=None)
    except Exception:                                         # noqa: BLE001
        contract = None
    out["contract"] = contract
    sql = ("SELECT COUNT(DISTINCT fcode),"
           " COUNT(DISTINCT CASE WHEN total_return_pct IS NOT NULL THEN fcode END),"
           " COUNT(DISTINCT CASE WHEN period_days=365 AND total_return_pct IS NOT NULL THEN fcode END),"
           " COUNT(DISTINCT CASE WHEN period_days=365 AND total_return_pct IS NOT NULL"
           "   AND end_date=? THEN fcode END)"
           " FROM fund_metric_daily WHERE as_of=?")
    params: list[Any] = [metric_date, metric_date]
    if contract:
        sql += " AND formula_contract=?"
        params.append(contract)
    try:
        row = conn.execute(sql, params).fetchone()
    except Exception:                                         # noqa: BLE001 - 旧库/测试桩
        return out
    if row:
        out["record_count"] = int(row[0] or 0)
        out["any_period_count"] = int(row[1] or 0)
        out["one_year_count"] = int(row[2] or 0)
        out["one_year_as_of_count"] = int(row[3] or 0)
        out["one_year_stale_count"] = max(0, out["one_year_count"] - out["one_year_as_of_count"])
    return out


def _facts(conn, cfg, result: dict[str, Any] | None, business_date: str) -> dict[str, Any]:
    result = result or {}
    nav_date = result.get("nav_date") or _one(
        conn, "SELECT MAX(nav_date) FROM fund_nav_daily WHERE unit_nav IS NOT NULL")
    nav_count = None
    if nav_date:
        nav_count = _one(conn, "SELECT COUNT(DISTINCT fcode) FROM fund_nav_daily"
                               " WHERE nav_date=? AND unit_nav IS NOT NULL", (str(nav_date),))
    metric_info = _metric_of_run(conn, cfg, result, result.get("stages"))
    metric_date = metric_info.get("metric_date")
    metric_count = metric_info.get("any_period_count")
    last_metric_date = _one(conn, "SELECT MAX(as_of) FROM fund_metric_daily")
    last_metric_count = None
    if last_metric_date:
        last_metric_count = _one(conn, "SELECT COUNT(DISTINCT fcode) FROM fund_metric_daily"
                                         " WHERE as_of=?", (str(last_metric_date),))
    pub = _pub_current(conn)
    screen = _screen_of_run(conn, result.get("screen_run_id")
                            or (result.get("run_id") if result.get("screen") else None))
    hold = _hold(conn)
    coverage = _coverage(conn, cfg, result.get("context_id"))
    status = _business_status(result, hold, coverage)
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
    business_daily = str(result.get("business_daily_run_id") or "").strip() or None
    run = {
        # 2026.12.5：报告修订运行（report_fix）不得冒充实际业务 daily；
        # 显式给出 business_daily_run_id 时，“本轮运行”一律指真实业务轮次。
        "daily_run_id": business_daily or result.get("daily_run_id"),
        "report_run_key": result.get("daily_run_id") if business_daily else None,
        "screen_run_id": result.get("screen_run_id")
        or (result.get("run_id") if result.get("screen") else None),
        "context_id": result.get("context_id"),
        "status": result.get("status"),
        "reason": result.get("reason"),
        "stage": result.get("stage"),
        "blocked_by": result.get("blocked_by"),
        "as_of": result.get("as_of"),
        "nav_date": result.get("nav_date"),
        "generation": result.get("generation"),
        "business_date": business_date,
    }
    return {
        "business_date": business_date,
        "latest_nav_date": str(nav_date) if nav_date else None,
        "latest_nav_count": int(nav_count) if nav_count is not None else None,
        "current_metric_date": metric_date,
        "current_metric_count": metric_count,
        "current_metric_counts": {
            "record_count": metric_info.get("record_count"),
            "any_period_count": metric_info.get("any_period_count"),
            "one_year_count": metric_info.get("one_year_count"),
            "one_year_as_of_count": metric_info.get("one_year_as_of_count"),
            "one_year_stale_count": metric_info.get("one_year_stale_count"),
        },
        "metric_contract": metric_info.get("contract"),
        "last_known_metric_date": str(last_metric_date) if last_metric_date else None,
        "last_known_metric_count": int(last_metric_count) if last_metric_count is not None else None,
        "formal_publication": pub,
        "screen_latest": screen,
        "hold": hold,
        "coverage": coverage,
        "gaps": gaps,
        "gap_recovery": _gap_recovery(result.get("stages")),
        "business_status": status,
        "run": run,
    }


def _fmt_pct(x: Any) -> str:
    try:
        return "%.4f%%" % float(x)
    except Exception:                                         # noqa: BLE001
        return str(x)


def _strict_gap_text(b: dict[str, Any]) -> str:
    """严格到期覆盖率差多少：按真实分母/阈值动态计算需补只数，不硬编码。"""
    try:
        num = int(b.get("num"))
        den = int(b.get("den"))
        thr = float(b.get("threshold") or 97.0)
    except Exception:                                         # noqa: BLE001
        return ""
    if b.get("pass") is True or den <= 0:
        return ""
    need = int(math.ceil(den * thr / 100.0))
    return "（需 %d，差 %d 只）" % (need, max(0, need - num))


def _md(report: dict[str, Any]) -> str:
    f = report["facts"]
    pub = f.get("formal_publication") or {}
    cov = f.get("coverage") or {}
    due = cov.get("due_97") or {}
    strict = cov.get("due_strict_97") or {}
    full = cov.get("full_88") or {}
    st = f.get("business_status") or {}
    run = f.get("run") or {}
    hold = f.get("hold") or {}
    rec = f.get("gap_recovery") or {}
    lines = [
        "# Fundana 每日业务更新报告（%s）" % report["business_date"],
        "",
        "- 报告类型：**%s**" % ("正式榜单已更新" if report["kind"] == "formal_publication"
                                else "当日数据/指标更新（正式榜未更新）"),
        "- 更新状态：**%s**" % (st.get("label") or STATE_LABELS["unknown"]),
        "- 生成时间：%s" % report["generated_at"],
        "- 报告标识：%s · 修订 r%s · 格式 %s" % (
            report.get("report_id") or "—", report.get("revision") or "—",
            report.get("schema") or "—"),
        "- 本轮运行：daily=%s · screen=%s · context=%s%s" % (
            run.get("daily_run_id") or "未关联",
            run.get("screen_run_id") or "无",
            run.get("context_id") or "无",
            ("（本报告由修订运行 %s 生成）" % run["report_run_key"])
            if run.get("report_run_key") else ""),
        "- 本轮结果：%s%s%s" % (
            run.get("status") or "未知",
            ("（%s）" % run.get("reason")) if run.get("reason") else "",
            ("，阻塞：%s" % st.get("blocked_by")) if st.get("blocked_by") else ""),
        "- 最新可靠净值日：%s（%s 只）" % (f.get("latest_nav_date") or "未提供",
                                           f.get("latest_nav_count")),
        "- 本轮指标日：%s（%s 只，至少一个日截面周期有收益）" % (
            f.get("current_metric_date") or "本轮未刷新",
            f.get("current_metric_count") if f.get("current_metric_date") else "-"),
        "- 本轮指标统计：记录 %s 只 · 至少一个周期有值 %s 只 · 近1年有值 %s 只 · 近1年实际截止同日 %s 只 · 截止更早 %s 只（契约 %s）" % (
            (f.get("current_metric_counts") or {}).get("record_count"),
            (f.get("current_metric_counts") or {}).get("any_period_count"),
            (f.get("current_metric_counts") or {}).get("one_year_count"),
            (f.get("current_metric_counts") or {}).get("one_year_as_of_count"),
            (f.get("current_metric_counts") or {}).get("one_year_stale_count"),
            f.get("metric_contract") or "—"),
        "- 最近指标快照：%s（%s 只）" % (
            f.get("last_known_metric_date") or "未提供",
            f.get("last_known_metric_count")),
        "- 正式榜单：generation %s · 净值日 %s · 指标日 %s · 发布时间 %s" % (
            pub.get("generation"), pub.get("nav_as_of"), pub.get("metric_as_of"),
            pub.get("created_at")),
        "- 候选覆盖（目标净值日 %s）：严格到期 %s/%s=%s%s；普通到期 %s/%s=%s；全量 %s/%s=%s（%s）；普通到期证据构成 已证 %s · 历史兼容 %s · 未证 %s · 缺行 %s（分母为普通到期，不等同严格到期）" % (
            cov.get("target_nav_date") or "无",
            strict.get("num"), strict.get("den"), _fmt_pct(strict.get("pct")),
            _strict_gap_text(strict),
            due.get("num"), due.get("den"), _fmt_pct(due.get("pct")),
            full.get("num"), full.get("den"), _fmt_pct(full.get("pct")),
            cov.get("status"),
            (cov.get("due_evidence_mix") or {}).get("proven"),
            (cov.get("due_evidence_mix") or {}).get("legacy"),
            (cov.get("due_evidence_mix") or {}).get("unproven"),
            (cov.get("due_evidence_mix") or {}).get("missing")),
        "- 正式发布暂停：%s" % (
            "是（%s）" % hold.get("reason") if hold.get("active") else "否"),
    ]
    if report.get("previous_report_id"):
        lines.append("- 上一份报告：%s" % report["previous_report_id"])
    if rec:
        lines.append(
            "- 缺口补采（目标日 %s）：新入队 %s · 尝试 %s · 补上 %s · 仍未补 %s · 抓取失败 %s" % (
                rec.get("target_date"), rec.get("enqueued"), rec.get("attempted"),
                rec.get("resolved"), rec.get("still_missing"), rec.get("fetch_failed")))
    lines += ["", "## 相对上一份可信报告的变化", ""]
    for line in report.get("changes") or ["无实质数据变化"]:
        lines.append("- " + line)
    lines += ["", "## 本轮筛选快照", ""]
    sc = f.get("screen_latest")
    if sc:
        boards = sc.get("boards") or {}
        if str(sc.get("screen_contract") or "").startswith(PERFORMANCE_CONTRACT_PREFIX):
            lines.append("- run=%s · nav_as_of=%s · metric_as_of=%s · 债券基金表现榜=%s" % (
                sc.get("run_id"), sc.get("nav_as_of"), sc.get("metric_as_of"),
                boards.get("bond_stable", 0)))
        else:
            lines.append("- run=%s · nav_as_of=%s · metric_as_of=%s · boards=%s" % (
                sc.get("run_id"), sc.get("nav_as_of"), sc.get("metric_as_of"),
                json.dumps(boards, ensure_ascii=False)))
    else:
        lines.append("- 本轮未运行筛选（早退或未达执行阶段，沿用正式榜单 generation %s）"
                     % pub.get("generation"))
    lines += ["", "> 本报告为数据/指标更新摘要，不是收益预测；正式榜单只在全部门通过时更新。", ""]
    return "\n".join(lines)


def _pub_board_sets(conn, run_id: str | None) -> set[tuple[str, str]] | None:
    if not run_id:
        return None
    try:
        rows = conn.execute(
            "SELECT fcode, board FROM screen_pick WHERE run_id=?", (str(run_id),)).fetchall()
    except Exception:                                         # noqa: BLE001
        return None
    return {(str(r[0]), str(r[1])) for r in rows}


def _screen_contract(conn, run_id: str | None) -> str:
    if not run_id:
        return ""
    try:
        row = conn.execute("SELECT screen_contract FROM screen_run WHERE run_id=?",
                           (str(run_id),)).fetchone()
        return str(row[0] or "") if row else ""
    except Exception:                                         # noqa: BLE001
        return ""


def _formal_board_codes(conn, run_id: str | None, contract: str) -> set[str] | None:
    """正式发布成员：表现规则只有债券基金表现榜；旧规则=稳健+增强。"""
    if not run_id:
        return None
    boards = ("bond_stable",) if str(contract or "").startswith(
        PERFORMANCE_CONTRACT_PREFIX) else ("bond_stable", "bond_enhanced")
    try:
        rows = conn.execute(
            "SELECT fcode FROM screen_pick WHERE run_id=? AND board IN (%s)"
            % ",".join("?" * len(boards)), (str(run_id), *boards)).fetchall()
    except Exception:                                         # noqa: BLE001
        return None
    return {str(r[0]) for r in rows}


def _board_changes(conn, prev: dict[str, Any], facts: dict[str, Any]) -> list[str]:
    """只有两个真实 committed publication 的正式版本变化才能说榜单进出。"""
    pp = prev.get("facts") or {}
    p_pub = pp.get("formal_publication") or {}
    f_pub = facts.get("formal_publication") or {}
    pg, fg = p_pub.get("generation"), f_pub.get("generation")
    if pg is None or fg is None or pg == fg:
        return []
    p_run, f_run = p_pub.get("run_id"), f_pub.get("run_id")
    if not p_run or not f_run:
        return []
    p_contract = _screen_contract(conn, p_run)
    f_contract = _screen_contract(conn, f_run)
    if (p_contract.startswith(PERFORMANCE_CONTRACT_PREFIX)
            or f_contract.startswith(PERFORMANCE_CONTRACT_PREFIX)):
        a = _formal_board_codes(conn, p_run, p_contract)
        b = _formal_board_codes(conn, f_run, f_contract)
        if a is None or b is None:
            return []
        entered, exited = b - a, a - b
        if not entered and not exited:
            return ["正式榜单 gen %s→%s：正式版成员无进出" % (pg, fg)]
        label = ("债券基金表现榜" if f_contract.startswith(PERFORMANCE_CONTRACT_PREFIX)
                 else "正式榜单")
        return ["正式榜单 gen %s→%s 进出：进入 %d 条、退出 %d 条（%s +%d/-%d）" % (
            pg, fg, len(entered), len(exited), label, len(entered), len(exited))]
    a = _pub_board_sets(conn, p_run)
    b = _pub_board_sets(conn, f_run)
    if a is None or b is None:
        return []
    entered, exited = b - a, a - b
    if not entered and not exited:
        return ["正式榜单 gen %s→%s：正式版成员无进出" % (pg, fg)]
    by_board: dict[str, dict[str, int]] = {}
    for _code, board in entered:
        by_board.setdefault(board, {"entered": 0, "exited": 0})["entered"] += 1
    for _code, board in exited:
        by_board.setdefault(board, {"entered": 0, "exited": 0})["exited"] += 1
    parts = []
    for board in sorted(by_board):
        v = by_board[board]
        parts.append("%s +%d/-%d" % (BOARD_LABELS.get(board, board),
                                     v["entered"], v["exited"]))
    return ["正式榜单 gen %s→%s 进出：进入 %d 条、退出 %d 条（%s）" % (
        pg, fg, len(entered), len(exited), "；".join(parts))]


def _changes(conn, prev: dict[str, Any] | None, facts: dict[str, Any]) -> list[str]:
    if not prev:
        return ["首次生成每日更新报告（无可对比的上一份可信报告）"]
    out: list[str] = []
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
        out.append("本轮指标日 %s → %s（%s 只）" % (
            p.get("current_metric_date"), facts.get("current_metric_date"),
            facts.get("current_metric_count")))
    pp = (p.get("formal_publication") or {})
    fp = (facts.get("formal_publication") or {})
    if pp.get("generation") != fp.get("generation"):
        out.append("正式榜单 generation %s → %s（净值日 %s / 指标日 %s）" % (
            pp.get("generation"), fp.get("generation"),
            fp.get("nav_as_of"), fp.get("metric_as_of")))
        out.extend(_board_changes(conn, prev, facts))
    pc = p.get("coverage") or {}
    fc = facts.get("coverage") or {}
    if pc.get("status") != fc.get("status") or pc.get("blocked_by") != fc.get("blocked_by"):
        out.append("覆盖状态 %s → %s%s" % (
            pc.get("status"), fc.get("status"),
            ("（%s）" % fc.get("blocked_by")) if fc.get("blocked_by") else ""))
    pst = (p.get("business_status") or {})
    fst = (facts.get("business_status") or {})
    if pst.get("state") != fst.get("state"):
        out.append("更新状态：%s → %s" % (
            pst.get("label") or pst.get("state"), fst.get("label") or fst.get("state")))
    phr = bool((p.get("hold") or {}).get("active"))
    fhr = bool((facts.get("hold") or {}).get("active"))
    if phr != fhr:
        out.append("正式发布暂停：%s → %s" % ("是" if phr else "否", "是" if fhr else "否"))
    prec = p.get("gap_recovery") or {}
    frec = facts.get("gap_recovery") or {}
    if frec and int(frec.get("attempted") or 0) > 0 and (
            prec.get("target_date") != frec.get("target_date")
            or int(prec.get("resolved") or 0) != int(frec.get("resolved") or 0)):
        out.append("缺口补采（目标日 %s）：尝试 %s、补上 %s、仍未补 %s" % (
            frec.get("target_date"), frec.get("attempted"),
            frec.get("resolved"), frec.get("still_missing")))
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


def _load_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _find_prev(cfg, root: Path, business_date: str, run_key: str,
               generated_at: str) -> dict[str, Any] | None:
    """上一份可信报告：同业务日更早修订，或更早业务日的最新修订（跨日可比）。"""
    cands: list[dict[str, Any]] = []
    seen: set[str] = set()
    files = sorted(root.glob("daily_update_*.json"))
    lat = latest_path(cfg)
    if lat.is_file():
        files.append(lat)
    runs = root / "runs"
    if runs.is_dir():
        files.extend(sorted(runs.glob("*.json")))
    for path in files:
        r = _load_json(path)
        if not isinstance(r, dict) or not r.get("facts") or r.get("schema") != SCHEMA:
            continue
        key = str(r.get("run_key") or (r.get("facts") or {}).get("run", {}).get("daily_run_id")
                  or r.get("generated_at"))
        if key in seen or key == run_key:
            continue
        seen.add(key)
        bd = str(r.get("business_date") or "")
        if not bd or bd > business_date:
            continue
        if bd == business_date and _newer(r.get("generated_at"), generated_at):
            continue
        cands.append(r)
    if not cands:
        return None
    cands.sort(key=lambda r: (str(r.get("business_date") or ""),
                              str(r.get("generated_at") or "")))
    return cands[-1]


@contextmanager
def _write_guard(conn):
    """进程内互斥 + 可选 DB 租约（跨进程）；测试无锁表时退回仅进程锁。"""
    lease = None
    with _WRITE_LOCK:
        try:
            from . import lock as lock_mod
            lease = lock_mod.Lease(conn, "daily_report", ttl=120)
            lease.__enter__()
        except Exception:                                     # noqa: BLE001
            lease = None
        try:
            yield
        finally:
            if lease is not None:
                try:
                    lease.__exit__(None, None, None)
                except Exception:                             # noqa: BLE001
                    pass


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("%s.tmp-%s-%s" % (path.name, os.getpid(), uuid.uuid4().hex[:8]))
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            try:
                os.fsync(fh.fileno())
            except OSError:
                pass
        os.replace(tmp, path)
    finally:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass


def _monotonic_ok(existing: dict[str, Any] | None, generated_at: str, run_key: str) -> bool:
    if not existing:
        return True
    if str(existing.get("run_key") or "") == str(run_key):
        return True
    return not _newer(existing.get("generated_at"), generated_at)


def generate(cfg, conn, *, business_date: str | None = None,
             result: dict[str, Any] | None = None) -> dict[str, Any]:
    business_date = business_date or db.today_cn()
    root = Path(cfg.report_root) / "daily"
    root.mkdir(parents=True, exist_ok=True)
    result = dict(result or {})
    run_key = str(result.get("daily_run_id") or "").strip() or (
        "manual-%s" % db.now_iso())
    facts = _facts(conn, cfg, result, business_date)
    pub = facts.get("formal_publication") or {}
    status = facts.get("business_status") or {}
    generated_at = db.now_iso()

    with _write_guard(conn):
        # 同一次运行重复调用：返回已写好的不可变修订，不重写。
        run_json = root / "runs" / ("%s.json" % run_key)
        existing_run = _load_json(run_json)
        if isinstance(existing_run, dict) and existing_run.get("schema") == SCHEMA:
            return existing_run
        prev = _find_prev(cfg, root, business_date, run_key, generated_at)
        date_json = root / ("daily_update_%s.json" % business_date)
        existing_date = _load_json(date_json)
        revision = 1
        if isinstance(existing_date, dict):
            try:
                revision = int(existing_date.get("revision") or 1) + 1
            except (TypeError, ValueError):
                revision = 1
        new_pub = bool(result.get("generation")) and result.get("status") == "ok"
        report = {
            "schema": SCHEMA,
            "report_id": "%s#r%d" % (run_key, revision),
            "run_key": run_key,
            "revision": revision,
            "kind": "formal_publication" if new_pub else "data_update",
            "status_label": status.get("label") or STATE_LABELS["unknown"],
            "business_date": business_date,
            "generated_at": generated_at,
            "facts": facts,
            "changes": _changes(conn, prev, facts),
            "previous_report_id": prev.get("report_id") if prev else None,
            "note": ("本报告记录本轮真实运行与数据状态；不是收益预测。"
                     "正式榜单只在全部门通过时更新，数据/指标更新与正式 publication 身份独立。"),
        }
        text = _md(report)
        json_text = json.dumps(report, ensure_ascii=False, indent=2)
        # 1) 本轮不可变修订（按运行标识，不按日覆盖历史）。
        _atomic_write(run_json, json_text)
        _atomic_write(root / "runs" / ("%s.md" % run_key), text)
        # 2) 当日最新修订：单调保护（慢的旧 run 不覆盖已存在的新修订）。
        if _monotonic_ok(existing_date, generated_at, run_key):
            _atomic_write(date_json, json_text)
            _atomic_write(root / ("daily_update_%s.md" % business_date), text)
        # 3) 全局 latest：单调保护。
        existing_latest = load_latest(cfg)
        if _monotonic_ok(existing_latest, generated_at, run_key):
            _atomic_write(latest_path(cfg), json_text)
            _atomic_write(root / "latest.md", text)
        return report
