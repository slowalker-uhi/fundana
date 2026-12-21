"""D-157：把「持仓待核」做成可查询分组（只读，不占正式榜位）。

Stage 6.37：默认读取发布时冻结的 ``screen_decision.risk_json`` 中的
``holdings_eligibility``，不再用今天的数据重算历史结论。生产里的历史
``reason_codes_json`` 在 L2/L3 也可能带有 ``holdings_unknown`` 前缀（风险扫描
先于可投/锁定期判断），所以默认只返回最终停在 L8H 且冻结状态为
``holdings_unknown`` 的份额，并另列被前缀扫到的早期份额数量。

需要复核“按当前输入重算会怎样”时显式传 ``source="current"``；这种结果标
``basis="current_recomputed"``，绝不覆盖冻结结论。旧 run 没有 risk_json 列时
只能回退到重算，同样显式标注依据。
"""
from __future__ import annotations

import json
from typing import Any

from .. import holdings_evidence as H
from .. import risk_gate
from . import thresholds as T

REASON_PREFIX = "holdings_unknown:"


def _latest_run(conn) -> str | None:
    # Stage 6.38: default to the latest committed publication, not the newest
    # research/screen run (a shadow run must never change the formal review).
    try:
        row = conn.execute(
            "SELECT run_id FROM publication WHERE status='committed'"
            " ORDER BY generation DESC LIMIT 1").fetchone()
        if row and row[0]:
            return row[0]
    except Exception:                                      # noqa: BLE001 - legacy test DB
        pass
    row = conn.execute(
        "SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1").fetchone()
    return row[0] if row else None


def _has_col(conn, table: str, col: str) -> bool:
    try:
        return any(r[1] == col for r in conn.execute("PRAGMA table_info(%s)" % table))
    except Exception:                                      # noqa: BLE001
        return False


def _json(raw, default):
    try:
        v = json.loads(raw or "")
        return v if v is not None else default
    except (TypeError, ValueError):
        return default


def _reason_codes(raw) -> list:
    codes = _json(raw, [])
    return [c for c in codes if isinstance(c, str)] if isinstance(codes, list) else []


def _frozen_item(row: dict, run: dict) -> dict[str, Any] | None:
    """从冻结决策构造一条待核；状态不是 holdings_unknown 时返回 None。"""
    risk = _json(row.get("risk_json"), {})
    if not isinstance(risk, dict):
        return None
    hel = risk.get("holdings_eligibility")
    if not isinstance(hel, dict):
        return None
    if str(hel.get("state") or "") != H.HOLDINGS_UNKNOWN:
        return None
    codes = [c for c in _reason_codes(row.get("reason_codes_json"))
             if REASON_PREFIX in c]
    unknown = list(hel.get("unknown_constraints") or [])
    if not unknown:
        unknown = [c.split(REASON_PREFIX, 1)[1] for c in codes]
    if not unknown:
        return None
    return {
        "fcode": row["fcode"],
        "style": row.get("style_code") or "bond_pure",
        "name": row.get("name"),
        "layer_reached": row.get("layer_reached"),
        "state": hel.get("state"),
        "label": hel.get("label"),
        "scope": hel.get("holdings_scope"),
        "coverage_pct": hel.get("holdings_coverage_pct"),
        "report_period": hel.get("report_period"),
        "unknown_constraints": unknown,
        "violated_constraints": list(hel.get("violated_constraints") or []),
        "limited_constraints": list(hel.get("limited_constraints") or []),
        "constraints": hel.get("constraints") or [],
        "reason_codes": codes,
        "basis": "frozen_decision",
        "run_id": run.get("run_id"),
        "as_of": run.get("metric_as_of") or run.get("nav_as_of"),
    }


def _current_item(conn, row: dict, as_of: str, style_limits) -> dict[str, Any]:
    style = row.get("style_code") or "bond_pure"
    codes = [c for c in _reason_codes(row.get("reason_codes_json"))
             if REASON_PREFIX in c]
    limits = style_limits(style)
    el = H.eligibility(conn, row["fcode"], as_of, kind=risk_gate.bond_kind,
                       limits=limits)
    return {
        "fcode": row["fcode"], "style": style, "name": row.get("name"),
        "layer_reached": row.get("layer_reached"),
        "state": el["constraint_state"], "label": el["label"],
        "scope": el["holdings_scope"],
        "coverage_pct": el["holdings_coverage_pct"],
        "report_period": el["report_period"],
        "unknown_constraints": el["unknown_constraints"],
        "violated_constraints": el["violated_constraints"],
        "limited_constraints": el["limited_constraints"],
        "constraints": el["constraints"],
        "reason_codes": codes,
        "basis": "current_recomputed",
    }


def pending(conn, run_id: str | None = None, *, limit: int = 200,
            style_limits=None, source: str = "frozen",
            reason: str | None = None, board: str | None = None) -> dict[str, Any]:
    """某轮里因持仓证据 unknown 被拦下的基金（持仓待核分组）。

    默认 ``source="frozen"``：只读该 run 冻结的决策，返回最终 L8H 的待核份额；
    ``source="current"``：按当前数据库重算（旧诊断语义），结果标重算依据。
    ``style_limits`` 仅对重算生效，默认用 ``screen.engine._holdings_limits``。
    ``reason``（Stage 6.38）：按单项约束包含筛选（如 ``credit_issuer`` 或
    ``unknown:credit_issuer``），命中含该项的任意缺项组合，不再只匹配完整组合。
    """
    source = (source or "frozen").strip().lower()
    if source not in ("frozen", "current"):
        raise ValueError("unknown holdings review source: %s" % source)
    run_id = run_id or _latest_run(conn)
    if not run_id:
        return {"run_id": None, "count": 0, "total": 0, "items": [], "source": source,
                "reason": "no_screen_run"}
    run = conn.execute(
        "SELECT run_id, metric_as_of, nav_as_of, formula_contract, screen_contract,"
        " created_at FROM screen_run WHERE run_id=?", (run_id,)).fetchone()
    if run is None:
        raise ValueError("run_id 不存在: %s" % run_id)
    run = dict(run)
    as_of = run.get("metric_as_of") or run.get("nav_as_of")
    limit = max(1, int(limit or 200))
    has_risk = _has_col(conn, "screen_decision", "risk_json")
    base_sql = (
        "SELECT d.fcode, d.style_code, d.layer_reached, d.reason_codes_json,"
        + (" d.risk_json," if has_risk else "")
        + " (SELECT name FROM fund f WHERE f.fcode=d.fcode) AS name"
        " FROM screen_decision d WHERE d.run_id=? AND d.reason_codes_json LIKE ?"
    )
    params: list[Any] = [run_id, "%holdings_unknown%"]
    # 诊断：历史前缀扫到的份额数（含 L2/L3 已淘汰及已证超限）与最终待核分开。
    prefix_total = conn.execute(
        "SELECT COUNT(*) FROM screen_decision d WHERE d.run_id=?"
        " AND d.reason_codes_json LIKE ?", tuple(params)).fetchone()[0]
    if has_risk and source == "frozen":
        base_sql += " AND d.layer_reached='L8H'"
    base_sql += " ORDER BY d.fcode"
    raw_rows = [dict(r) for r in conn.execute(base_sql, params)]
    if source == "current" or not has_risk:
        from . import engine as screen_engine
        if style_limits is None:
            style_limits = screen_engine._holdings_limits
    items: list[dict[str, Any]] = []
    skipped_not_pending = 0
    for row in raw_rows:
        if source == "frozen" and has_risk:
            item = _frozen_item(row, run)
            if item is None:
                skipped_not_pending += 1
                continue
        else:
            try:
                item = _current_item(conn, row, as_of, style_limits)
            except Exception as exc:                         # noqa: BLE001
                item = {
                    "fcode": row["fcode"], "style": row.get("style_code") or "bond_pure",
                    "name": row.get("name"), "layer_reached": row.get("layer_reached"),
                    "unknown_constraints": [c.split(REASON_PREFIX, 1)[1] for c in
                                            _reason_codes(row.get("reason_codes_json"))
                                            if REASON_PREFIX in c],
                    "reason_codes": _reason_codes(row.get("reason_codes_json")),
                    "basis": "current_recomputed",
                    "error": "%s: %s" % (type(exc).__name__, exc),
                }
        items.append(item)
    raw_total = len(items)
    board_key = (board or "").strip() or None
    allowed_styles = None
    if board_key:
        allowed_styles = {
            T.BOARD_ENHANCED: set(T.ENHANCED_STYLES),
            T.BOARD_STABLE: set(T.STABLE_STYLES),
        }.get(board_key, {board_key})
        items = [it for it in items if it.get("style") in allowed_styles]
    all_total = len(items)
    prefix_scanned = (prefix_total if not board_key else
                      sum(1 for r in raw_rows
                          if (r.get("style_code") or "bond_pure") in allowed_styles))
    by_constraint: dict[str, int] = {}
    for item in items:
        for c in item.get("unknown_constraints") or []:
            by_constraint[c] = by_constraint.get(c, 0) + 1
    reason_key = None
    if reason is not None:
        r = str(reason).strip()
        if r.startswith("unknown:"):
            r = r[len("unknown:"):]
        elif r.startswith(REASON_PREFIX):
            r = r[len(REASON_PREFIX):]
        if r and r != "all":
            reason_key = r
            items = [it for it in items
                     if reason_key in (it.get("unknown_constraints") or [])]
    total = len(items)
    items = items[:limit]
    note = ("持仓待核：证据不足以证明每条适用硬门满足；不占正式榜位、"
            "不参与正式排名，但保留研究价值。")
    if source == "frozen":
        note += " 本列表为筛选时冻结结论；当前补证/重算须另看，不覆盖历史。"
        if not has_risk:
            note += " 旧 run 缺少 risk_json，以下为当前输入重算。"
    else:
        note += " 当前输入重算，仅用于复核，不代表筛选时冻结结论。"
    return {
        "run_id": run_id,
        "as_of": as_of,
        "formula_contract": run.get("formula_contract"),
        "screen_contract": run.get("screen_contract"),
        "run_created_at": run.get("created_at"),
        "source": source,
        "basis": ("frozen_decision" if source == "frozen" and has_risk
                  else "current_recomputed"),
        "count": len(items),
        "total": total,
        "total_before_reason": all_total,
        "board": board_key,
        "reason": reason_key,
        "by_constraint": dict(sorted(by_constraint.items())),
        "prefix_rows_scanned": prefix_scanned,
        "prefix_outside_final": max(0, prefix_scanned - all_total),
        "raw_pending_before_board": raw_total,
        "layer8h_prefix_not_pending": skipped_not_pending,
        "items": items,
        "note": note,
    }
