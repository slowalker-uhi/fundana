"""D-158：日表多契约（formula_contract）的真实盘点与单版本读取守卫。

背景：`fund_metric_daily` 允许同一 (fcode, as_of, period_days) 在**同一 as_of** 上
同时存在多个 formula_contract 的行（12-11 实测 12.1 与 12.2 并存）。这本身是合法的
历史保留，但必须满足两条：

1. **同一次评估只读一个契约**。读取入口 `metrics.pit.load_as_of/load_latest` 都带
   `formula_contract` 参数；本模块提供 `read_one()` 作为"显式选版"的唯一入口，
   禁止用 MAX(computed_at) 或裸 JOIN 把后来重算的行混进历史预测。
2. **混合母体必须可被看见**。`inventory()` 给出每个契约的行数/基金数/日期范围，
   以及跨契约重复键的计数——报告引用这些数字，而不是声称"没有重复"。

本模块只读，不删历史、不改写；旧契约行必须保留（D-158 明确不 DELETE 12.1）。
"""
from __future__ import annotations

from typing import Any


def _contracts(conn, as_of: str | None = None) -> list[str]:
    sql = "SELECT DISTINCT formula_contract FROM fund_metric_daily"
    args: tuple = ()
    if as_of:
        sql += " WHERE as_of=?"
        args = (as_of,)
    return [r[0] for r in conn.execute(sql, args).fetchall() if r[0]]


def inventory(conn, as_of: str | None = None, *, period_days: int | None = None) -> dict[str, Any]:
    """按契约盘点行数/基金数/日期范围，并统计跨契约重复键。"""
    where = []
    args: list = []
    if as_of:
        where.append("as_of=?")
        args.append(as_of)
    if period_days is not None:
        where.append("period_days=?")
        args.append(int(period_days))
    clause = (" WHERE " + " AND ".join(where)) if where else ""
    per_contract = []
    for contract in _contracts(conn, as_of):
        row = conn.execute(
            "SELECT COUNT(*), COUNT(DISTINCT fcode), MIN(as_of), MAX(as_of),"
            " COUNT(DISTINCT as_of) FROM fund_metric_daily WHERE formula_contract=?"
            + (" AND " + " AND ".join(where) if where else ""),
            (contract, *args)).fetchone()
        per_contract.append({"contract": contract, "rows": int(row[0] or 0),
                             "codes": int(row[1] or 0),
                             "as_of_min": row[2], "as_of_max": row[3],
                             "as_of_days": int(row[4] or 0)})
    dup_row = conn.execute(
        "SELECT COUNT(*) FROM (SELECT fcode, as_of, period_days FROM fund_metric_daily"
        + clause + " GROUP BY fcode, as_of, period_days"
        " HAVING COUNT(DISTINCT formula_contract) > 1)", tuple(args)).fetchone()
    dup_keys = int(dup_row[0] or 0) if dup_row else 0
    total_row = conn.execute("SELECT COUNT(*) FROM fund_metric_daily" + clause, tuple(args)).fetchone()
    return {"as_of": as_of, "period_days": period_days,
            "contracts": per_contract, "contract_count": len(per_contract),
            "rows": int(total_row[0] or 0) if total_row else 0,
            "cross_contract_duplicate_keys": dup_keys,
            "single_contract": len(per_contract) == 1,
            "note": ("跨契约重复键必须为 0 才可宣称'唯一母体'；历史契约行保留不删，"
                     "读取侧按 formula_contract 锁定。")}


def run_contract(conn, run_id: str, *, formal_contract: str | None = None) -> dict[str, Any]:
    """某轮 screen_run 实际用的是哪个契约、该 as_of 上还有哪些契约行。"""
    run = conn.execute(
        "SELECT run_id, formula_contract, nav_as_of, metric_as_of, screen_contract, batch_id"
        " FROM screen_run WHERE run_id=?", (run_id,)).fetchone()
    if run is None:
        raise ValueError("run_id 不存在: %s" % run_id)
    row = dict(run)
    as_of = row.get("metric_as_of") or row.get("nav_as_of")
    inv = inventory(conn, as_of) if as_of else {"contracts": [], "contract_count": 0}
    others = [c["contract"] for c in inv["contracts"] if c["contract"] != row.get("formula_contract")]
    return {"run_id": run_id, "run_contract": row.get("formula_contract"),
            "metric_as_of": as_of, "screen_contract": row.get("screen_contract"),
            "batch_id": row.get("batch_id"),
            "formal_contract_config": formal_contract,
            "contracts_at_as_of": [c["contract"] for c in inv["contracts"]],
            "other_contracts_at_as_of": others,
            "cross_contract_duplicate_keys": inv.get("cross_contract_duplicate_keys"),
            "aligned_with_formal": (None if not formal_contract
                                    else row.get("formula_contract") == formal_contract)}


def read_one(conn, as_of: str, formula_contract: str, *, mode: str = "auto"):
    """显式选版读取：委托给 metrics.pit，只返回该契约的行。

    单独包一层是为了让"这次评估读的是哪一版"成为调用方必须写出来的参数，
    而不是从库里的 MAX(computed_at) 隐式决定。
    """
    if not formula_contract:
        raise ValueError("read_one 需要显式 formula_contract（禁止隐式选版）")
    from . import pit
    return pit.resolve(conn, as_of, formula_contract, mode=mode)
