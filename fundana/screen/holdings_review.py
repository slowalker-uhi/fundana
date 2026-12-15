"""D-157：把「持仓待核」做成可查询分组（只读，不占正式榜位）。

正式榜只收"每项适用硬门都有可靠证据证明满足"的基金；证据不足（unknown）的基金
留在观察池的「持仓待核」里，保留研究价值但不参与正式排名。本模块不新增主页面、
不写库，只从既有 `screen_decision` 的原因码找出这批基金，并按当前输入重算
逐约束证据（下界/上界/限值/判定），供 API/报告引用。
"""
from __future__ import annotations

import json
from typing import Any

from .. import holdings_evidence as H
from .. import risk_gate

REASON_PREFIX = "holdings_unknown:"


def _latest_run(conn) -> str | None:
    row = conn.execute(
        "SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1").fetchone()
    return row[0] if row else None


def pending(conn, run_id: str | None = None, *, limit: int = 200,
            style_limits=None) -> dict[str, Any]:
    """某轮里因持仓证据 unknown 被拦下的基金（持仓待核分组）。

    `style_limits` 默认用 `screen.engine._holdings_limits`（按风格取硬门），
    测试可注入固定 limits。返回 {"run_id","count","items":[...]}；每条含
    fcode/style/layer/unknown_constraints/constraints 明细与 label。
    """
    run_id = run_id or _latest_run(conn)
    if not run_id:
        return {"run_id": None, "count": 0, "items": [], "reason": "no_screen_run"}
    run = conn.execute(
        "SELECT run_id, metric_as_of, nav_as_of, formula_contract, screen_contract"
        " FROM screen_run WHERE run_id=?", (run_id,)).fetchone()
    if run is None:
        raise ValueError("run_id 不存在: %s" % run_id)
    run = dict(run)
    as_of = run.get("metric_as_of") or run.get("nav_as_of")
    rows = conn.execute(
        "SELECT d.fcode, d.style_code, d.layer_reached, d.reason_codes_json,"
        " (SELECT name FROM fund f WHERE f.fcode=d.fcode) AS name"
        " FROM screen_decision d"
        " WHERE d.run_id=? AND d.reason_codes_json LIKE ? ORDER BY d.fcode LIMIT ?",
        (run_id, "%" + REASON_PREFIX + "%", int(limit))).fetchall()

    if style_limits is None:
        from . import engine as screen_engine
        style_limits = screen_engine._holdings_limits

    items = []
    for r in rows:
        style = r["style_code"] or "bond_pure"
        try:
            reasons = json.loads(r["reason_codes_json"] or "[]")
        except (TypeError, ValueError):
            reasons = []
        codes = [c for c in reasons if isinstance(c, str) and REASON_PREFIX in c]
        limits = style_limits(style)
        try:
            el = H.eligibility(conn, r["fcode"], as_of, kind=risk_gate.bond_kind,
                               limits=limits)
        except Exception as exc:                         # noqa: BLE001
            items.append({"fcode": r["fcode"], "style": style,
                          "name": r["name"],
                          "layer_reached": r["layer_reached"],
                          "unknown_constraints": [c.split(REASON_PREFIX, 1)[1]
                                                  for c in codes],
                          "error": "%s: %s" % (type(exc).__name__, exc)})
            continue
        items.append({
            "fcode": r["fcode"], "style": style,
            "name": r["name"],
            "layer_reached": r["layer_reached"],
            "state": el["constraint_state"],
            "label": el["label"],
            "scope": el["holdings_scope"],
            "coverage_pct": el["holdings_coverage_pct"],
            "report_period": el["report_period"],
            "unknown_constraints": el["unknown_constraints"],
            "violated_constraints": el["violated_constraints"],
            "limited_constraints": el["limited_constraints"],
            "constraints": el["constraints"],
            "reason_codes": codes,
        })
    return {"run_id": run_id, "as_of": as_of,
            "formula_contract": run.get("formula_contract"),
            "screen_contract": run.get("screen_contract"),
            "count": len(items), "items": items,
            "note": ("持仓待核：证据不足以证明每条适用硬门满足；不占正式榜位、"
                     "不参与正式排名，但保留研究价值。")}
