"""发布口径绑定：把一个"正式净值日"与它自己的覆盖证据焊在一起（Stage 6.12 / F-78）。

## 为什么要这个模块

Stage 6.11 的 gen100 是这样一种状态：

* `publication.nav_as_of = 2026-12-10`（对外宣称的正式净值日）
* `screen_run.freshness_json.nav.effective_date = 2026-12-04`、`effective_coverage_pct = 95.09`
  （旧 90% 全量口径选出来的历史有效日）
* `run_context_v2.coverage_pct = 88.88`（12-10 当天的全量覆盖率）
* `run_context_v2.pools_json.coverage_policy.due = 7720/7932 = 97.32%`（12-10 当天的到期口径）

三个数字来自三个不同日期/不同分母，却同时挂在同一次发布上。任何下游消费者
（API、前端、报告、外部用户）只要读到其中一个，就会得到一个无法与其他两个对账的
结论。D-73 选择方案 A：**同日期、同快照、同基金池**算一次资格，不足即阻断新发布；
旧日期只能作为明确标注的历史状态，不能用来证明新日期合格。

## 冻结口径

`build()` 在 daily 建上下文时调用一次，产出不可变对象：

* `target_nav_date`：本次资格判定的唯一净值日（= 对外发布的 nav_as_of）
* `latest_observed_date`：当日基金池里真实观测到的最新净值日（只用于解释 lag）
* `legacy_90` / `full_88` / `due_97`：三条门的分子、分母、百分比、阈值、是否通过
* `by_class`：到期分母按披露节奏的拆分，必须与 `due_97.den` 逐项相加一致
* `source_snapshot`：context_id、legacy 有效日、legacy 覆盖率、policy 目标日
* `qualified` / `blocked_by` / `eligible_nav_date`

`evidence_id` 是上述语义字段的 sha256 前缀。任何字段变化都会换 id，因此发布行
只要能对上 id，就能证明"这条发布用的就是这份证据"，而不是事后重算出来的另一份。

## 兼容

库内已有的历史发布（gen98/99/100 等）没有证据对象。它们不会被改写、不会被删除，
只会在 `publication_assessment` 里被标注为 `reconstructed`（由当时冻结的
pools_json 重建）或 `unverifiable`。历史事实保留，结论标注清楚。
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

SCHEMA_VERSION = "coverage-evidence-2026.12.2"

BLOCK_MISSING = "coverage_evidence_missing"
BLOCK_DATE = "coverage_date_mismatch"
BLOCK_DENOM = "coverage_denominator_mismatch"
BLOCK_GATE = "coverage_gate_failed"
BLOCK_REGRESSION = "coverage_business_date_regression"
BLOCK_FUTURE = "coverage_target_after_business_date"
BLOCK_INCONSISTENT = "coverage_snapshot_inconsistent"
BLOCK_INSUFFICIENT = "coverage_evidence_incomplete"
BLOCK_UNBOUND = "coverage_evidence_unbound"

FULL_THRESHOLD = 88.0
DUE_THRESHOLD = 97.0
LEGACY_THRESHOLD = 90.0

STATUS_QUALIFIED = "qualified"
STATUS_UNQUALIFIED = "unqualified"
# 三条"不否决、但也不许据此发布"的状态：
#   unbound      本轮没有 policy 读数（pre-6.10 夹具/历史快照），只有旧 90% 线
#   incomplete   有 policy 但缺同日全量读数，无法判 88% 线
#   inconsistent policy 与 report 不是同一份快照（分子/分母对不上）
# 区别在于 runcontext 只对 unqualified 清空 nav_as_of；其余三种保留现有有效日
# 作为"历史状态"，但 qualified=False，commit/gate 一律拒绝新发布。
STATUS_INCONSISTENT = "inconsistent"
STATUS_INCOMPLETE = "incomplete"
STATUS_UNBOUND = "unbound"
STATUS_STALE = "stale_evidence"
STATUS_UNVERIFIED = "unverified"


def _pct(num, den) -> float | None:
    try:
        num, den = int(num), int(den)
    except (TypeError, ValueError):
        return None
    if den <= 0:
        return None
    return round(100.0 * num / den, 4)


def _gate(num, den, threshold: float, *, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    num_i = int(num or 0)
    den_i = int(den or 0)
    pct = _pct(num_i, den_i)
    out = {"num": num_i, "den": den_i, "pct": pct, "threshold": float(threshold),
           "pass": bool(pct is not None and pct >= float(threshold))}
    if extra:
        out.update(extra)
    return out


def _canonical(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _evidence_id(payload: dict[str, Any]) -> str:
    return hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()[:32]


def build(report: dict[str, Any] | None, *, business_date: str,
          nav_as_of: str | None, universe_hash: str | None = None,
          context_id: str | None = None, computed_at: str | None = None,
          max_history: int = 30) -> dict[str, Any]:
    """从一次 coverage_report 快照产出冻结证据对象（纯函数，不读库）。"""
    report = report or {}
    sd = report.get("should_disclose") or {}
    policy = report.get("coverage_policy") or {}
    business_date = str(business_date or "")[:10]
    legacy_eff = str(sd.get("effective_date") or "")[:10] or None
    legacy_pct = sd.get("coverage_pct")
    if legacy_pct is None:
        legacy_pct = sd.get("effective_coverage_pct")

    history = []
    for row in (sd.get("by_date") or [])[:max_history]:
        history.append({"date": str(row.get("date") or "")[:10],
                        "funds": int(row.get("funds") or 0),
                        "coverage_pct": row.get("coverage_pct")})
    latest_observed = history[0]["date"] if history else legacy_eff

    pool_size = int(sd.get("size") or 0)
    legacy = _gate(sd.get("covered"), pool_size, LEGACY_THRESHOLD)
    target = str(nav_as_of or "")[:10] or str(policy.get("target_date") or "")[:10] or None
    exact = policy.get("exact_date_coverage") or {}
    legacy_same_date = bool(legacy_eff and target and legacy_eff == target)
    # 全量口径必须来自"目标日自己"的那份快照：policy 的 exact_date_coverage 是同
    # 日重算读数；没有它时只允许在同日 legacy 读数上取 88% 线。拿旧日期的 95%
    # 去证明新日期合格正是 F-78 要消灭的东西，所以这里宁可不判，也不借用。
    if exact:
        full = _gate(exact.get("num"), exact.get("den"), FULL_THRESHOLD)
        full["source"] = "policy_exact"
    elif legacy_same_date:
        full = _gate(sd.get("covered"), pool_size, FULL_THRESHOLD)
        full["source"] = "legacy_same_date"
    else:
        full = _gate(0, 0, FULL_THRESHOLD)
        full["source"] = "unavailable"
        full["pass"] = False
    by_class = policy.get("by_class") or {}
    # DUE-01：strict 读数历史上只写在 policy["params"]["due_strict"] 里（decide()
    # 顶层漏拷），导致 build() 读不到 → source=unavailable / den=0。顶层优先，
    # 缺失时回落到同一份 params（同一 summarize 输出，不是另一套数字）。
    _strict = policy.get("due_strict") or (policy.get("params") or {}).get("due_strict") or {}
    due_strict = _gate(_strict.get("covered"), _strict.get("denominator"), DUE_THRESHOLD,
                       extra={"needed": _strict.get("needed"),
                              "shortfall": _strict.get("shortfall"),
                              "slack": _strict.get("slack"),
                              "reasons": policy.get("due_strict_reasons"),
                              "source": "policy_due_strict" if _strict else "unavailable",
                              "source_path": ("policy.due_strict" if policy.get("due_strict")
                                              else ("policy.params.due_strict" if _strict
                                                    else None))})
    due = _gate(policy.get("verified_due_covered"), policy.get("due_universe_size"),
                DUE_THRESHOLD, extra={"by_class": by_class,
                                      "unknown_or_unverified_due":
                                      policy.get("unknown_or_unverified_due")})
    denom_sum = 0
    for ent in by_class.values():
        try:
            denom_sum += int((ent or {}).get("due") or 0)
        except (TypeError, ValueError):
            continue
    denominator_ok = bool(due["den"] == 0 or denom_sum == due["den"])
    # 同源核对：exact.den 必须等于本快照的池子大小；同一天时分子也必须相等。
    # 只做记录与阻断，不用它改写任何一方的数字。
    pool_den_ok = bool(full["den"] == 0 or not pool_size or full["den"] == pool_size)
    num_ok = True
    if exact and legacy_same_date and legacy["num"]:
        num_ok = bool(full["num"] == legacy["num"])
    full_num_ok = bool(pool_den_ok and num_ok)
    consistency = {"pool_size_matches": pool_den_ok, "numerator_matches": num_ok,
                   "legacy_same_date": legacy_same_date,
                   "full_gate_source": full.get("source"),
                   "pool_size": pool_size, "full_den": full["den"]}
    has_policy = bool(policy) and any(k in policy for k in ("mode", "target_date", "qualified"))
    full_known = full.get("source") != "unavailable"
    due_known = bool(due["den"] > 0)
    if not has_policy:
        status = STATUS_UNBOUND
    elif not policy.get("qualified"):
        status = STATUS_UNQUALIFIED
    elif not target or not full_known or not due_known:
        status = STATUS_INCOMPLETE
    elif not (full["pass"] and due["pass"] and denominator_ok):
        status = STATUS_UNQUALIFIED
    elif not full_num_ok:
        status = STATUS_INCONSISTENT
    else:
        status = STATUS_QUALIFIED
    qualified = status == STATUS_QUALIFIED
    blocked_by = [str(x) for x in (policy.get("blocked_by") or [])]
    if not denominator_ok or not pool_den_ok:
        blocked_by.append(BLOCK_DENOM)
    if not num_ok:
        blocked_by.append(BLOCK_INCONSISTENT)
    if status == STATUS_UNBOUND:
        blocked_by.append(BLOCK_UNBOUND)
    elif status == STATUS_INCOMPLETE:
        blocked_by.append(BLOCK_INSUFFICIENT)
    elif status == STATUS_UNQUALIFIED and policy.get("qualified"):
        blocked_by.append(BLOCK_GATE)      # 读数齐全但没过线；policy 自己的码已在上方
    if not qualified and not blocked_by:
        blocked_by.append(BLOCK_GATE)

    payload = {
        "schema_version": SCHEMA_VERSION,
        "business_date": business_date,
        "target_nav_date": target,
        "latest_observed_date": latest_observed,
        "pool_size": pool_size,
        "universe_hash": universe_hash,
        "legacy_90": legacy,
        "full_88": full,
        "due_97": due,
        "due_strict_97": due_strict,
        "due_evidence_mix": policy.get("due_evidence_mix") or {},
        "denominator_sums_ok": denominator_ok,
        "mode": policy.get("mode"),
        "policy_target_date": str(policy.get("target_date") or "")[:10] or None,
        "policy_qualified": bool(policy.get("qualified")),
        "status": status,
        "consistency": consistency,
        "qualified": qualified,
        "eligible_nav_date": target if qualified else None,
        "blocked_by": sorted(set(x for x in blocked_by if x)),
        "source_snapshot": {
            "context_id": context_id,
            "legacy_effective_date": legacy_eff,
            "legacy_coverage_pct": legacy_pct,
            "legacy_coverage_basis": "legacy_90_full_pool",
            "policy_target_date": str(policy.get("target_date") or "")[:10] or None,
            "policy_mode": policy.get("mode"),
        },
        "by_date": history,
        "computed_at": computed_at,
    }
    payload["evidence_id"] = _evidence_id({k: v for k, v in payload.items()
                                          if k != "computed_at"})
    return payload


def from_pools(pools: dict[str, Any] | None, *, business_date: str,
               nav_as_of: str | None = None, universe_hash: str | None = None,
               context_id: str | None = None, computed_at: str | None = None) -> dict[str, Any]:
    """由 run_context_v2.pools_json 重建证据（历史发布评估用，不改库）。"""
    pools = pools or {}
    report = {"should_disclose": pools.get("should_disclose") or {},
              "coverage_policy": pools.get("coverage_policy") or {}}
    target = nav_as_of or str((pools.get("coverage_policy") or {}).get("target_date") or "")
    return build(report, business_date=business_date, nav_as_of=target or None,
                 universe_hash=universe_hash, context_id=context_id,
                 computed_at=computed_at)


def verify(evidence: dict[str, Any] | None, *, nav_as_of: str | None,
           business_date: str | None = None,
           max_lag_days: int | None = None) -> dict[str, Any]:
    """发布前校验：证据必须存在、目标日必须等于发布日、门禁必须通过。"""
    codes: list[str] = []
    if not evidence or not evidence.get("schema_version"):
        return {"ok": False, "codes": [BLOCK_MISSING], "status": STATUS_UNVERIFIED,
                "detail": "运行上下文没有冻结覆盖证据（F-78）"}
    target = str(evidence.get("target_nav_date") or "")[:10] or None
    nav = str(nav_as_of or "")[:10] or None
    if not nav or not target or nav != target:
        codes.append(BLOCK_DATE)
    if not evidence.get("qualified"):
        est = str(evidence.get("status") or "")
        if est == STATUS_UNBOUND:
            codes.append(BLOCK_UNBOUND)
        elif est == STATUS_INCONSISTENT:
            codes.append(BLOCK_INCONSISTENT)
        elif est == STATUS_INCOMPLETE:
            codes.append(BLOCK_INSUFFICIENT)
        else:
            codes.append(BLOCK_GATE)
    if evidence.get("denominator_sums_ok") is False:
        codes.append(BLOCK_DENOM)
    bd = str(business_date or "")[:10]
    if bd and target and target > bd:
        codes.append(BLOCK_FUTURE)
    if bd and target and target < bd and nav and nav < bd:
        # 目标日老于业务日本身是允许的（净值滞后），但必须记录；只有当发布行
        # 声称的净值日比证据目标日更新时才是回归，已由 BLOCK_DATE 覆盖。
        pass
    lag = None
    if bd and target:
        from datetime import date
        try:
            lag = (date.fromisoformat(bd) - date.fromisoformat(target)).days
        except ValueError:
            lag = None
    if max_lag_days is not None and lag is not None and lag > int(max_lag_days):
        codes.append(BLOCK_REGRESSION)
    codes = sorted(set(codes))
    status = STATUS_QUALIFIED if not codes else (
        STATUS_STALE if BLOCK_DATE in codes and evidence.get("qualified") else STATUS_UNQUALIFIED)
    return {"ok": not codes, "codes": codes, "status": status,
            "target_nav_date": target, "nav_as_of": nav, "lag_days": lag,
            "evidence_id": evidence.get("evidence_id"),
            "blocked_by": list(evidence.get("blocked_by") or [])}


def status_label(evidence: dict[str, Any] | None, *, nav_as_of: str | None) -> str:
    """给 UI/API 的单一数据状态标签。"""
    if not evidence or not evidence.get("schema_version"):
        return STATUS_UNVERIFIED
    res = verify(evidence, nav_as_of=nav_as_of)
    return res["status"]


def assess_publication(evidence: dict[str, Any], *, publication_id: str,
                       run_id: str, nav_as_of: str | None, business_date: str | None,
                       basis: str = "reconstructed") -> dict[str, Any]:
    res = verify(evidence, nav_as_of=nav_as_of, business_date=business_date)
    if res["ok"]:
        verdict = "qualified"
    elif evidence.get("qualified"):
        verdict = "date_mismatch"
    else:
        # 不能把"没有读数"判成"不合格"：unbound/incomplete 是证据不足，
        # inconsistent 是快照自相矛盾，只有明确未过线才是 unqualified。
        verdict = str(evidence.get("status") or STATUS_UNQUALIFIED)
        if verdict not in (STATUS_UNBOUND, STATUS_INCOMPLETE, STATUS_INCONSISTENT):
            verdict = STATUS_UNQUALIFIED
    return {
        "publication_id": publication_id,
        "run_id": run_id,
        "assessed_at": None,
        "basis": basis,
        "verdict": verdict,
        "codes": res["codes"],
        "evidence_id": evidence.get("evidence_id"),
        "target_nav_date": evidence.get("target_nav_date"),
        "nav_as_of": nav_as_of,
        "coverage_pct": (evidence.get("full_88") or {}).get("pct"),
        "due_pct": (evidence.get("due_97") or {}).get("pct"),
        "legacy_pct": (evidence.get("legacy_90") or {}).get("pct"),
        "business_date": business_date,
    }

def _evidence_state(ctx_row: dict[str, Any] | None, *, what: str) -> dict[str, Any]:
    """校验一份候选/正式上下文的冻结覆盖证据，返回结构化状态（只读）。"""
    out: dict[str, Any] = {
        "nav_as_of": None, "coverage_as_of": None, "target_nav_date": None,
        "latest_observed_date": None, "qualified": None, "status": STATUS_UNVERIFIED,
        "blocked_by": [], "evidence_id": None, "basis": None, "full_88": None,
        "due_97": None, "due_strict_97": None, "legacy_90": None, "note": None,
    }
    if not ctx_row:
        out["note"] = "%s没有运行上下文" % what
        out["qualified"] = False
        out["blocked_by"] = [BLOCK_MISSING]
        return out
    ctx = dict(ctx_row)
    out["nav_as_of"] = ctx.get("nav_as_of")
    out["coverage_as_of"] = ctx.get("coverage_as_of")
    out["latest_observed_date"] = ctx.get("latest_observed_date")
    raw = ctx.get("coverage_evidence_json")
    if not raw:
        out["note"] = "%s上下文没有冻结覆盖证据" % what
        out["qualified"] = False
        out["blocked_by"] = [BLOCK_MISSING]
        return out
    try:
        evidence = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        out["note"] = "覆盖证据无法解析"
        out["qualified"] = False
        out["blocked_by"] = [BLOCK_MISSING]
        return out
    if not isinstance(evidence, dict):
        out["note"] = "覆盖证据格式不可识别"
        out["qualified"] = False
        out["blocked_by"] = [BLOCK_MISSING]
        return out
    # 未合格候选的 run_context_v2.nav_as_of 会被清空；用证据自身目标日校验门禁，
    # 否则会把"覆盖不足"误报成"日期不一致"。
    nav_for_check = ctx.get("nav_as_of") or evidence.get("target_nav_date")
    res = verify(evidence, nav_as_of=nav_for_check,
                 business_date=ctx.get("business_date"))
    ev_blocked = [str(x) for x in (evidence.get("blocked_by") or []) if x]
    res_codes = [str(x) for x in (res.get("codes") or []) if x]
    if res["ok"]:
        merged_blocked = ev_blocked
    else:
        # 证据自己的门禁码（如 due_strict_obligation_below_97）优先；泛化的
        # coverage_gate_failed 只在证据没有更具体原因时才保留，避免 UI 只看到
        # "覆盖未达门槛"而看不出到底是 strict 到期不足。
        merged_blocked = list(ev_blocked)
        for c in res_codes:
            if c == BLOCK_GATE and ev_blocked:
                continue
            if c not in merged_blocked:
                merged_blocked.append(c)
    out.update({
        "target_nav_date": evidence.get("target_nav_date"),
        "latest_observed_date": evidence.get("latest_observed_date"),
        "coverage_as_of": evidence.get("target_nav_date") or ctx.get("coverage_as_of"),
        "evidence_id": evidence.get("evidence_id"),
        "qualified": bool(evidence.get("qualified")) and res["ok"],
        "status": res["status"],
        "blocked_by": merged_blocked,
        "full_88": evidence.get("full_88"), "due_97": evidence.get("due_97"),
        "due_strict_97": evidence.get("due_strict_97"),
        "due_evidence_mix": evidence.get("due_evidence_mix") or {},
        "legacy_90": evidence.get("legacy_90"),
        "basis": (evidence.get("source_snapshot") or {}).get("policy_mode"),
    })
    if not res["ok"]:
        if BLOCK_DATE in res_codes:
            out["note"] = ("证据目标日 %s 与上下文净值日 %s 不一致"
                           % (evidence.get("target_nav_date"), ctx.get("nav_as_of")))
        elif ev_blocked:
            out["note"] = "覆盖证据未达门槛：%s" % "、".join(ev_blocked)
        else:
            out["note"] = "覆盖证据未通过校验"
    return out


def _candidate_context(conn) -> dict[str, Any] | None:
    """最新一次已发生的 daily 轮及其候选上下文（不是旧正式 screen_run）。"""
    run_row = None
    try:
        run_row = conn.execute(
            "SELECT run_id, status, started_at, finished_at, notes, mode"
            " FROM run WHERE mode IN ('daily','rescreen')"
            " AND COALESCE(notes,'') NOT LIKE 'domain=%'"
            " ORDER BY started_at DESC, run_id DESC LIMIT 1"
        ).fetchone()
    except Exception:                                          # noqa: BLE001
        run_row = None
    ctx_row = None
    try:
        if run_row is not None:
            run_row = dict(run_row)
            ctx_row = conn.execute(
                "SELECT context_id, run_id, screen_run_id, business_date, nav_as_of,"
                " metric_as_of, coverage_evidence_json, coverage_as_of,"
                " latest_observed_date, created_at, status"
                " FROM run_context_v2 WHERE run_id=? LIMIT 1", (run_row["run_id"],)).fetchone()
        else:
            # 兼容：没有 run 表记录的历史库，退回最近一次构建的候选上下文。
            ctx_row = conn.execute(
                "SELECT context_id, run_id, screen_run_id, business_date, nav_as_of,"
                " metric_as_of, coverage_evidence_json, coverage_as_of,"
                " latest_observed_date, created_at, status"
                " FROM run_context_v2 ORDER BY created_at DESC, context_id DESC LIMIT 1"
            ).fetchone()
    except Exception:                                          # noqa: BLE001
        ctx_row = None
    ctx = dict(ctx_row) if ctx_row is not None else None
    if run_row is not None:
        if ctx is None:
            ctx = {"context_id": None, "run_id": run_row.get("run_id"),
                   "screen_run_id": None, "business_date": None, "nav_as_of": None,
                   "coverage_evidence_json": None, "created_at": None}
        ctx["run_status"] = run_row.get("status")
        ctx["started_at"] = run_row.get("started_at")
        ctx["finished_at"] = run_row.get("finished_at")
        ctx["run_notes"] = run_row.get("notes")
    return ctx


def _formal_publication(conn) -> dict[str, Any] | None:
    """最新 committed 正式发布（冻结事实，不表示当前候选合格）。"""
    try:
        row = conn.execute(
            "SELECT publication_id, generation, run_id, context_id, nav_as_of,"
            " metric_as_of, created_at, coverage_as_of, coverage_evidence_id,"
            " coverage_pct, coverage_qualified, coverage_basis"
            " FROM publication WHERE status='committed'"
            " ORDER BY generation DESC LIMIT 1").fetchone()
    except Exception:                                          # noqa: BLE001
        return None
    if row is None:
        return None
    pub = dict(row)
    out = {
        "publication_id": pub.get("publication_id"),
        "generation": pub.get("generation"),
        "nav_as_of": pub.get("nav_as_of"),
        "metric_as_of": pub.get("metric_as_of"),
        "created_at": pub.get("created_at"),
        "run_id": pub.get("run_id"),
        "context_id": pub.get("context_id"),
        "business_date": None,
        "coverage_as_of": pub.get("coverage_as_of"),
        "evidence_id": pub.get("coverage_evidence_id"),
        "basis": pub.get("coverage_basis"),
        "qualified": (None if pub.get("coverage_qualified") is None
                      else bool(pub.get("coverage_qualified"))),
        "status": (STATUS_QUALIFIED if pub.get("coverage_qualified")
                   else (STATUS_UNQUALIFIED if pub.get("coverage_qualified") is not None
                         else STATUS_UNVERIFIED)),
        "full_88": None, "due_97": None, "due_strict_97": None, "legacy_90": None,
        "frozen": True,
        "note": "正式发布冻结快照（发布当时资格，不代表当前候选覆盖）",
    }
    try:
        if pub.get("context_id"):
            crow = conn.execute(
                "SELECT business_date, coverage_evidence_json, latest_observed_date"
                " FROM run_context_v2 WHERE context_id=?", (pub.get("context_id"),)).fetchone()
            if crow is not None:
                crow = dict(crow)
                out["business_date"] = crow.get("business_date")
                raw = crow.get("coverage_evidence_json")
                ev = json.loads(raw) if raw else None
                if isinstance(ev, dict):
                    out["full_88"] = ev.get("full_88")
                    out["due_97"] = ev.get("due_97")
                    out["due_strict_97"] = ev.get("due_strict_97")
                    out["legacy_90"] = ev.get("legacy_90")
    except Exception:                                          # noqa: BLE001
        pass
    return out


def latest_status(conn, cfg=None) -> dict[str, Any]:
    """当前对外状态：最新候选覆盖 + 正式冻结 + 证据（API/UI 单一来源）。

    顶层字段以**最新一次已发生的 daily 轮及其候选上下文**为起点（不再从旧
    screen_run 起算），并单独给出 `candidate` 与 `formal` 两段：
      * candidate：最新候选覆盖资格、证据、目标日、阻塞原因与运行身份；
      * formal：最新 committed 正式发布冻结的净值日/指标日/发布当时资格。
    只读。没有发布或没有证据时照样返回结构，qualified=None 表示"无法证明"，
    绝不用覆盖率数字暗示合格，也不用上次正式合格覆盖今天的候选。
    """
    candidate_ctx = _candidate_context(conn)
    formal = _formal_publication(conn)
    cand = _evidence_state(candidate_ctx, what="最新候选")
    cand.update({
        "scope": "candidate",
        "run_id": (candidate_ctx or {}).get("run_id"),
        "daily_run_id": (candidate_ctx or {}).get("run_id"),
        "screen_run_id": (candidate_ctx or {}).get("screen_run_id"),
        "context_id": (candidate_ctx or {}).get("context_id"),
        "business_date": (candidate_ctx or {}).get("business_date"),
        "created_at": (candidate_ctx or {}).get("created_at"),
        "run_status": (candidate_ctx or {}).get("run_status"),
        "started_at": (candidate_ctx or {}).get("started_at"),
        "finished_at": (candidate_ctx or {}).get("finished_at"),
        "run_notes": (candidate_ctx or {}).get("run_notes"),
    })
    if candidate_ctx is None:
        cand["note"] = "没有已发生的 daily 候选运行"
    elif not (candidate_ctx or {}).get("context_id"):
        cand["note"] = ("最新 daily 轮 %s 尚未建立候选上下文（状态 %s）"
                        % (candidate_ctx.get("run_id"),
                           candidate_ctx.get("run_status")))
    out: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION, "scope": "candidate",
        "nav_as_of": cand.get("nav_as_of"), "coverage_as_of": cand.get("coverage_as_of"),
        "target_nav_date": cand.get("target_nav_date"),
        "latest_observed_date": cand.get("latest_observed_date"),
        "business_date": cand.get("business_date"),
        "qualified": cand.get("qualified"), "status": cand.get("status"),
        "blocked_by": cand.get("blocked_by") or [],
        "evidence_id": cand.get("evidence_id"), "basis": cand.get("basis"),
        "generation": (formal or {}).get("generation"),
        "publication_id": (formal or {}).get("publication_id"),
        "run_id": cand.get("run_id"),
        "daily_run_id": cand.get("daily_run_id"),
        "screen_run_id": cand.get("screen_run_id"),
        "context_id": cand.get("context_id"),
        "full_88": cand.get("full_88"), "due_97": cand.get("due_97"),
        "due_strict_97": cand.get("due_strict_97"),
        "due_evidence_mix": cand.get("due_evidence_mix") or {},
        "legacy_90": cand.get("legacy_90"),
        "note": cand.get("note"),
        "candidate": cand,
        "formal": formal,
    }
    return out
