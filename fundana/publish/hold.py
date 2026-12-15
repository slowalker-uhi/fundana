"""发布暂停状态（publish hold）：正式 publication 的唯一开关。

设计约束（Stage 6.22 §4.1 / OPS-01 / D-157）：

* **只挡发布，不挡采集**。hold 生效期间 daily 依然采集净值、解析日期证据、补缺口、
  跑指标/筛选、做备份、刷新成熟前瞻；只是不写新 publication、不切指针。
* **持久化 + 重启安全**。状态落 `publish_hold`（0081），容器重启/进程重启都读得到，
  不依赖“scheduler 停了”这种进程级手段，也不依赖 UI 隐藏。
* **force 不能静默解除**。`enforce()` 不接收 force 参数，任何入口都不能用 force 绕过；
  解除只能走 `release()`，并写 actor/reason/证据事件。
* **所有入口同一道闸**。真正的写 publication 只在 `publish/commit.py:commit()`，
  因此闸门装在那里，daily / CLI / revision / recovery republish 自动全部覆盖。

状态语义沿用保管库里的三态写法：`active=1` 表示「正式发布暂停」，
`active=0` 表示「允许正常门禁决定是否发布」——注意 hold 解除不等于允许发布，
覆盖/日期/风险门/恢复点仍然照原样判定。
"""
from __future__ import annotations

import json
from typing import Any

from .. import db
from .verify import PublicationError

SCOPE_FORMAL = "formal_publication"
TABLE = "publish_hold"
EVENT_TABLE = "publish_hold_event"

# 允许写进事件的入口名（只做归类，不做权限判断）
ENTRYPOINTS = (
    "daily", "cli", "api", "scheduler", "recovery", "test",
)


class PublicationHeld(PublicationError):
    """hold 生效时，任何正式发布入口必须抛这个异常（不是降级为 warning）。

    继承 PublicationError 是有意的：CLI / 手工发布 / 恢复脚本里已有的
    `except publish.PublicationError` 会把它当成发布失败处理（返回非零），
    不会因为多了一种“被暂停”而继续往下写跟踪榜。
    """

    def __init__(self, status: dict[str, Any], *, entrypoint: str = "unknown",
                 run_id: str | None = None):
        self.status = status or {}
        self.entrypoint = entrypoint
        self.run_id = run_id
        reason = self.status.get("reason") or "unspecified"
        set_at = self.status.get("set_at") or "?"
        super().__init__(
            "publication_held: %s（自 %s，入口 %s）；正式发布被独立暂停，"
            "解除需显式 release，force 不能绕过" % (reason, set_at, entrypoint))


def _has_table(conn, name: str) -> bool:
    try:
        return conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
        ).fetchone() is not None
    except Exception:                                        # noqa: BLE001
        return False


def _row(conn):
    if not _has_table(conn, TABLE):
        return None
    return conn.execute(
        "SELECT hold_id, active, scope, reason, release_conditions, set_at, set_by,"
        " released_at, released_by, updated_at FROM %s WHERE hold_id=1" % TABLE
    ).fetchone()


def status(conn) -> dict[str, Any]:
    """读取当前 hold 状态。

    三种 basis 必须分开（它们对运维含义完全不同）：
    * `table`      —— 表在、有状态行；
    * `no_row`     —— 表在但从未写过（等于“没有 hold”，正常初始状态）；
    * `table_missing` —— 旧库没迁移过 0081：只读场景返回 inactive，但必须能被报告看见。
    """
    row = _row(conn)
    if row is None:
        return {"active": False, "scope": SCOPE_FORMAL, "reason": None,
                "release_conditions": None, "set_at": None, "set_by": None,
                "released_at": None, "released_by": None, "updated_at": None,
                "basis": "no_row" if _has_table(conn, TABLE) else "table_missing"}
    keys = ("hold_id", "active", "scope", "reason", "release_conditions", "set_at",
            "set_by", "released_at", "released_by", "updated_at")
    out = dict(zip(keys, row))
    out["active"] = bool(out.get("active"))
    out["basis"] = "table"
    return out


def _event(conn, action: str, *, actor: str | None, run_id: str | None,
           entrypoint: str | None, reason: str | None, detail: dict | None = None) -> None:
    if not _has_table(conn, EVENT_TABLE):
        return
    conn.execute(
        "INSERT INTO %s(at, action, actor, run_id, entrypoint, reason, detail_json)"
        " VALUES(?,?,?,?,?,?,?)" % EVENT_TABLE,
        (db.now_iso(), action, actor, run_id, entrypoint, reason,
         None if detail is None else json.dumps(detail, ensure_ascii=False, sort_keys=True)))
    conn.commit()


def activate(conn, reason: str, *, actor: str, entrypoint: str = "cli",
             run_id: str | None = None,
             release_conditions: str | None = None) -> dict[str, Any]:
    """打开 hold。reason 必填：空理由等于没有可审计的暂停依据。"""
    reason = (reason or "").strip()
    actor = (actor or "").strip()
    if not reason:
        raise ValueError("publish hold 需要非空 reason")
    if not actor:
        raise ValueError("publish hold 需要非空 actor")
    if not _has_table(conn, TABLE):
        raise RuntimeError("publish_hold 表不存在：先执行显式迁移（0081）")
    now = db.now_iso()
    prev = status(conn)
    conn.execute(
        "INSERT INTO %s(hold_id, active, scope, reason, release_conditions, set_at, set_by,"
        " released_at, released_by, updated_at) VALUES(1,1,?,?,?,?,?,NULL,NULL,?)"
        " ON CONFLICT(hold_id) DO UPDATE SET active=1, scope=excluded.scope,"
        " reason=excluded.reason, release_conditions=excluded.release_conditions,"
        " set_at=excluded.set_at, set_by=excluded.set_by, updated_at=excluded.updated_at"
        % TABLE,
        (SCOPE_FORMAL, reason, release_conditions, now, actor, now))
    conn.commit()
    _event(conn, "activate" if not prev.get("active") else "no_change", actor=actor,
           run_id=run_id, entrypoint=entrypoint, reason=reason,
           detail={"previous": prev.get("reason"), "scope": SCOPE_FORMAL,
                   "release_conditions": release_conditions})
    return status(conn)


def release(conn, *, actor: str, reason: str, entrypoint: str = "cli",
            run_id: str | None = None, evidence: dict | None = None) -> dict[str, Any]:
    """显式解除 hold。必须给出 actor/reason/evidence，缺一项就拒绝。

    这里刻意不做“条件自动满足就解除”的推断：解除是新 publication 的前提，
    必须由人（或经授权的流程）带着真实证据触发，并留事件。
    """
    actor = (actor or "").strip()
    reason = (reason or "").strip()
    if not actor:
        raise ValueError("release 需要非空 actor")
    if not reason:
        raise ValueError("release 需要非空 reason")
    if not evidence:
        raise ValueError("release 需要 evidence（覆盖/风险/恢复点等真实依据）")
    if not _has_table(conn, TABLE):
        raise RuntimeError("publish_hold 表不存在：先执行显式迁移（0081）")
    cur = status(conn)
    if not cur.get("active"):
        return cur
    now = db.now_iso()
    conn.execute(
        "UPDATE %s SET active=0, released_at=?, released_by=?, updated_at=? WHERE hold_id=1"
        % TABLE, (now, actor, now))
    conn.commit()
    _event(conn, "release", actor=actor, run_id=run_id, entrypoint=entrypoint,
           reason=reason, detail={"evidence": evidence, "held_reason": cur.get("reason"),
                                  "held_since": cur.get("set_at")})
    return status(conn)


def enforce(conn, *, entrypoint: str, run_id: str | None = None) -> dict[str, Any]:
    """发布闸门：active 就抛 PublicationHeld 并记 blocked 事件，否则返回状态。

    没有 force 形参——这是有意的。任何 `--force` / `--allow-older` 都不改变这里。
    """
    st = status(conn)
    if not st.get("active"):
        return st
    _event(conn, "blocked_attempt", actor="publish", run_id=run_id,
           entrypoint=entrypoint, reason=st.get("reason"),
           detail={"scope": st.get("scope"), "set_at": st.get("set_at")})
    raise PublicationHeld(st, entrypoint=entrypoint, run_id=run_id)


def events(conn, limit: int = 20) -> list[dict[str, Any]]:
    if not _has_table(conn, EVENT_TABLE):
        return []
    rows = conn.execute(
        "SELECT event_id, at, action, actor, run_id, entrypoint, reason, detail_json"
        " FROM %s ORDER BY event_id DESC LIMIT ?" % EVENT_TABLE, (int(limit),)).fetchall()
    keys = ("event_id", "at", "action", "actor", "run_id", "entrypoint", "reason", "detail_json")
    return [dict(zip(keys, r)) for r in rows]


def blocked_attempts(conn, *, since: str | None = None) -> int:
    if not _has_table(conn, EVENT_TABLE):
        return 0
    if since:
        row = conn.execute(
            "SELECT COUNT(*) FROM %s WHERE action='blocked_attempt' AND at>=?" % EVENT_TABLE,
            (since,)).fetchone()
    else:
        row = conn.execute(
            "SELECT COUNT(*) FROM %s WHERE action='blocked_attempt'" % EVENT_TABLE).fetchone()
    return int(row[0] or 0) if row else 0
