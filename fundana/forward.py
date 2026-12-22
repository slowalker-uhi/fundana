"""前瞻验证（§15 / ADR-048）：冻结每轮正式榜，用**之后的**净值检验它。

三条纪律（缺一不可，否则前瞻就是自证）：
1. 只取 nav_date > cohort.business_date 的净值 —— 绝不用建仓日之前的数据（防未来函数）；
2. 样本不足一律 not_ready，**绝不写 0 收益**；净值断流（清盘/停牌）记 unverifiable 且不剔除，
   因为"消失的基金"本身就是结论的一部分；
3. 证据等级按"有多少独立决策月份的成熟 cohort"决定，不允许用同一批数据重复计数升级。

对照组分两类：
- control_style：同风格、基础门禁通过但未入选 —— 回答"选出来的比没选的好吗"；
- control_risk：同风格里冻结时点风险最接近的 3 只 —— 回答"同样的风险预算下更好吗"。
"""
from __future__ import annotations

import hashlib
import json
import statistics
import uuid
from datetime import date, timedelta
from typing import Any

from . import db

FORMAL_BOARDS = ("bond_stable", "bond_enhanced")
NON_FORMAL_LAYERS = ("L6C", "L7", "L8")


def _f(cfg, key: str, default):
    # F-115: dict.get 的关键字 default 只对配置对象成立，纯 dict 会抛
    # TypeError: dict.get() takes no keyword arguments。统一走位置参数。
    # 2026-12-15（Stage 6.23）：Config.get(*keys, default=None) 的第二个位置参数
    # 是"下一级键"而不是 default —— 传 {} 会触发 `k not in node` 的
    # TypeError: unhashable type: 'dict'（生产 HOLD-02 早退任务 forward 失败根因）。
    if cfg is None:
        return default
    if isinstance(cfg, dict):
        v = cfg.get("forward") or {}
    else:
        v = cfg.get("forward", default={}) or {}
    return v.get(key, default) if isinstance(v, dict) else default


def _cols(conn, table: str) -> set:
    try:
        return {r[1] for r in conn.execute("PRAGMA table_info(%s)" % table)}
    except Exception:                                        # noqa: BLE001
        return set()


def _revision_filter(conn) -> str:
    """F-69：同日修订产生的 cohort 不是新的独立预测样本（D-71）。"""
    return "" if "is_revision" not in _cols(conn, "forward_cohort") else \
        " AND COALESCE(is_revision, 0) = 0"


# ── Stage 6.14 §8：前瞻观察的 append-only 修订留痕（F-86） ──────────────────
# 背景：forward_observation 一直是原地 UPDATE（生产 201,192 行），一条 matured
# 什么时候算出来、基于哪一版输入、有没有被重算过，事后无从回答。这里只加留痕，
# 判定口径（horizon 30/90/180/365、matured / not_ready / unverifiable）一行不动。
REVISION_TABLE = "forward_observation_revision"

# 观察载荷：status + 结果数值 + 依据字段。整份载荷进 prev_value / new_value（JSON），
# 所以修订行自带"当时是按什么算的"，不必回头去猜。
OBSERVATION_FIELDS = ("status", "start_date", "end_date", "n_obs", "max_gap_days",
                      "start_lag_days", "total_return_pct", "annual_dec", "mdd_dec",
                      "reason_code", "input_hash")

# 计算输入指纹的口径版本：收益路径、窗口规则、门槛任一改变都要进位，
# 否则"同 hash"会被误读成"同输入"（F-109）。
# 2026.12.2：指纹从"净值行 + 版本"扩到真实输入全集（公司行为 / 费率 / 窗口规则 /
# config_hash），旧口径的 hash 与新口径不可比，故进位。
FORWARD_CONTRACT = "forward-observe-2026.12.6"

# 0071 给修订台账补的列（F-109）。旧库/最小 schema 没有这些列时，写入端按
# PRAGMA table_info 自动降级，绝不因缺列抛异常（与 0065/0069 的兼容策略一致）。
REVISION_EXTRA_COLUMNS = ("formula_contract", "config_hash", "input_hash",
                          "prev_input_hash", "trigger", "supersedes_revision_id")

# 什么算"结论变了"：状态 + 结果数值。依据字段（n_obs / end_date / reason_code…）
# 会随净值到账每天变化，但它们不改变结论；若一并算作变更，not_ready 行会每天刷一条
# 修订，留痕立刻被噪声淹没。§8 要回答的是"结论何时变、基于哪版输入"。
JUDGMENT_FIELDS = ("status", "total_return_pct", "annual_dec", "mdd_dec")


def observation_id(cohort_id: str, fcode: str, horizon_days: int) -> str:
    """观察行的稳定业务主键。

    forward_observation 的主键是 (cohort_id, fcode, horizon_days) 三元组，没有单列 id；
    修订台账用它的字符串形式做外键，避免为了留痕去改主键。
    """
    return "%s|%s|%d" % (cohort_id, fcode, int(horizon_days))


def _split_observation_id(value) -> tuple[str, str, int] | None:
    parts = str(value or "").rsplit("|", 2)
    if len(parts) != 3:
        return None
    try:
        return parts[0], parts[1], int(parts[2])
    except ValueError:
        return None


def _tables(conn) -> set:
    try:
        return {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
    except Exception:                                        # noqa: BLE001
        return set()


def _canonical(payload) -> dict:
    """载荷规范化：固定字段顺序、缺字段补 None、浮点按 1e-10 归一。

    浮点归一很重要：同一次计算重跑两次，链式复利的末位可能差 1e-16，
    不归一就会把"同值重算"误判成变更、凭空产生修订。
    """
    if not isinstance(payload, dict):
        try:
            payload = dict(payload)
        except Exception:                                    # noqa: BLE001
            payload = {}
    out: dict[str, Any] = {}
    for k in OBSERVATION_FIELDS:
        v = payload.get(k)
        if isinstance(v, bool):
            v = int(v)
        elif isinstance(v, float):
            v = round(v, 10)
        out[k] = v
    return out


def _judgment(canon: dict) -> tuple:
    return tuple(canon.get(k) for k in JUDGMENT_FIELDS)


def _row_get(row, key: str, default=None):
    if row is None:
        return default
    try:
        return row[key]
    except (IndexError, KeyError):
        return default


# ── F-109：输入指纹要覆盖的真实输入 ─────────────────────────────────────────
# 只把净值行塞进 hash 不够。同一批净值在不同外部事实下算出的东西不可比：
# 公司行为会改写收益链（0061/0067 起事件参与复权），费率决定费后口径，
# 窗口/门槛规则一改整条判定就换了。这些输入分三层取：
#   cohort 级静态（口径契约 / config_hash / 代码版本 / 无风险利率 / 冻结时刻）、
#   基金级动态（公司行为快照 / 费率快照）、
#   观察级（净值行 + 起算日 + target + grace + 最小点数比例与期望点数）。


def _expected_points(horizon: int, min_ratio: float) -> int:
    """到期所需最少净值点数。_observe 用它判 insufficient_points，指纹也必须同口径。"""
    return max(3, int(round(horizon * 252.0 / 365.0 * min_ratio)))


def _cohort_inputs(cohort: dict) -> dict[str, Any]:
    """cohort 级静态输入。freeze_json 是建 cohort 时冻结的不可变快照。"""
    freeze: dict = {}
    raw = cohort.get("freeze_json")
    if raw:
        try:
            freeze = json.loads(raw) or {}
        except (TypeError, ValueError):
            freeze = {}
    return {
        "business_date": str(cohort.get("business_date") or "")[:10],
        "formula_contract": str(cohort.get("formula_contract")
                                or freeze.get("formula_contract") or ""),
        "config_hash": str(freeze.get("config_hash") or ""),
        "code_version": str(freeze.get("code_version") or ""),
        "risk_free_rate": freeze.get("risk_free_rate"),
        "frozen_at": str(freeze.get("frozen_at") or "")[:19],
    }


def _digest(obj) -> str:
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True,
                                     default=str).encode("utf-8")).hexdigest()


def _aux_inputs(conn) -> dict[str, dict]:
    """按 fcode 汇总会影响收益/成本口径的外部输入：公司行为与费率。

    两张表都很小（事件按基金几十条、费率按基金几档），整表读一次比每只基金各查
    两次便宜得多。缺表（旧库 / 测试里的最小 schema）时退化为空映射，指纹照常算，
    只是标记"本库无此类输入"，不抛异常。
    """
    events: dict[str, list] = {}
    try:
        for r in conn.execute(
                "SELECT fcode, event_type, ex_date, cash_per_unit, split_factor, unit_basis,"
                " revision, COALESCE(observed_at, '') FROM fund_corporate_action"
                " ORDER BY fcode, ex_date, event_type"):
            events.setdefault(r["fcode"], []).append(list(r))
    except Exception:                                        # noqa: BLE001
        events = {}
    fees: dict[str, list] = {}
    try:
        for r in conn.execute(
                "SELECT fcode, kind, tier_no, amount_lo_cny, amount_hi_cny, days_lo, days_hi,"
                " rate_pct, discount_pct, fixed_cny FROM fund_fee_tier"
                " ORDER BY fcode, kind, tier_no"):
            fees.setdefault(r["fcode"], []).append(list(r))
    except Exception:                                        # noqa: BLE001
        fees = {}
    try:
        for r in conn.execute(
                "SELECT fcode, mgr_fee_pct, trust_fee_pct, sales_fee_pct, has_discount"
                " FROM fund_fee_meta ORDER BY fcode"):
            fees.setdefault(r["fcode"], []).append(["meta"] + list(r)[1:])
    except Exception:                                        # noqa: BLE001
        pass
    return {"events": {k: _digest(v) for k, v in events.items()},
            "fees": {k: _digest(v) for k, v in fees.items()}}


def _member_roles(conn, cohort_id: str) -> dict[str, set]:
    """(cohort, fcode) -> 角色集合。同一基金可以同时是 formal 与对照（或多条 matched_to），
    但经济观察只有一条 —— 汇总必须按观察聚合，不能按 member 行聚合（F-105/F-106）。"""
    out: dict[str, set] = {}
    for r in conn.execute(
            "SELECT fcode, role FROM forward_member WHERE cohort_id=?", (cohort_id,)):
        out.setdefault(r["fcode"], set()).add(r["role"])
    return out


def _obs_row(conn, key):
    try:
        return conn.execute(
            "SELECT * FROM forward_observation"
            " WHERE cohort_id=? AND fcode=? AND horizon_days=?", key).fetchone()
    except Exception:                                        # noqa: BLE001
        return None


def _write_observation(conn, key, payload: dict, cols: set, *, revision_no: int,
                       computed_at: str | None, touch: str, exists: bool,
                       touch_only: bool = False) -> None:
    """落当前值。列按库内实况取（旧库可能没有 revision_no / last_computed_at）。

    - 值变了（或首写）才写 computed_at —— 它表示"当前值产生的时刻"；
    - last_computed_at / last_attempted_at 每次求值都刷新 —— 表示"最后一次被求值"；
    - touch_only=True 只刷新时间戳，载荷一个字节都不写（输入指纹未变的幂等重算）。
    三条合起来才能回答"这条 matured 是不是被重算过、重算有没有改变结论"。
    """
    touch_only = touch_only and exists          # 首写必须带完整载荷，不能只写时间戳
    data: list[tuple[str, Any]] = [] if touch_only else [
        (k, payload.get(k)) for k in OBSERVATION_FIELDS if k in cols]
    if "revision_no" in cols:
        data.append(("revision_no", revision_no))
    if "last_computed_at" in cols:
        data.append(("last_computed_at", touch))
    if "last_attempted_at" in cols:
        data.append(("last_attempted_at", touch))
    if computed_at is not None and "last_value_changed_at" in cols:
        data.append(("last_value_changed_at", computed_at))
    if exists:
        if computed_at is not None and "computed_at" in cols:
            data.append(("computed_at", computed_at))
        if not data:
            return
        sets = ", ".join("%s=?" % k for k, _ in data)
        conn.execute("UPDATE forward_observation SET %s"
                     " WHERE cohort_id=? AND fcode=? AND horizon_days=?" % sets,
                     tuple(v for _, v in data) + tuple(key))
        return
    data.extend([("cohort_id", key[0]), ("fcode", key[1]), ("horizon_days", key[2])])
    if "computed_at" in cols:
        data.append(("computed_at", computed_at or touch))
    names = ", ".join(k for k, _ in data)
    marks = ", ".join("?" * len(data))
    conn.execute("INSERT INTO forward_observation(%s) VALUES(%s)" % (names, marks),
                 tuple(v for _, v in data))


def record_revision(conn, observation_id, *, prev, new, inputs_version, reason,
                    publication_id=None, computed_at=None, formula_contract=None,
                    config_hash=None, trigger=None, supersedes=None) -> dict[str, Any]:
    """前瞻观察的**唯一**写入口：先落当前值，再（仅当结论变化时）追加一条修订。

    prev 传 None = 由本函数按 observation_id 回读现有行（推荐，调用方不必自己维护前值）；
    也可显式传上一版载荷用于回放/补录。new 是本次算出的载荷（_observe 的返回值）。

    三种写入形态（F-106 幂等 / F-108 时间语义）：
    1. 首写或结论变化 -> 落载荷 + computed_at + last_value_changed_at，追加一条修订；
    2. 输入指纹变了但结论没变 -> 只更新证据字段与指纹，computed_at / last_value_changed_at
       一律不动（值没变就不是"值变更时刻"），也不产生修订；
    3. 输入指纹与上次一致（同一 cohort 重复 evaluate）-> 只刷新 last_attempted_at /
       last_computed_at，载荷一个字节都不写，修订零新增。这是幂等的关键：日常
       due_only 重跑不会把同一批输入再算一遍账。

    其余规则不变：
    - 只有 JUDGMENT_FIELDS 真的变化才写 revision；
    - 首写（库内无该行）写一条 is_initial=1 的修订，prev_* 为 NULL；
    - revision_no 自增，且恒等于该 observation 在台账里的条数（首写 = 1）；
    - same_day_revision_of 指向同一 observation **当天**上一条 revision_id（本地日期）；
    - supersedes_revision_id 指向该 observation 上一条修订（跨天也指），rev 链条不断；
    - formula_contract / config_hash / input_hash / prev_input_hash / trigger 落台账，
      库内没有这些列（0069 之前的旧库）时按列实况自动降级，不抛异常。

    事务由调用方控制（与 create_cohort / evaluate 一致）：本函数不 commit。
    """
    oid = str(observation_id)
    key = _split_observation_id(oid)
    stamp = str(computed_at or db.now_iso())
    cols = _cols(conn, "forward_observation")
    row = _obs_row(conn, key) if key is not None else None

    if prev is not None:
        prev_payload = prev
    elif row is not None:
        prev_payload = {k: _row_get(row, k) for k in OBSERVATION_FIELDS}
    else:
        prev_payload = None

    prev_canon = _canonical(prev_payload) if prev_payload is not None else None
    new_canon = _canonical(new)
    if new_canon.get("status") is None:
        raise ValueError("record_revision: new 载荷必须带 status")

    # 指纹：没有新指纹时沿用旧值 —— 绝不把已有指纹写回 NULL，也绝不给历史 NULL 行
    # 凭空补一个（历史 NULL = unknown，只有真实计算才允许产生指纹）。
    prev_hash = prev_canon.get("input_hash") if prev_canon else None
    new_hash = new_canon.get("input_hash") or prev_hash
    new_canon["input_hash"] = new_hash
    inputs_same = bool(prev_hash) and prev_hash == new_hash

    initial = prev_canon is None
    changed = initial or _judgment(prev_canon) != _judgment(new_canon)

    cur_no = 0
    try:
        cur_no = int(_row_get(row, "revision_no") or 0)
    except (TypeError, ValueError):
        cur_no = 0
    rev_no = cur_no + 1 if changed else cur_no

    if key is not None:
        _write_observation(conn, key, new_canon, cols, revision_no=rev_no,
                           computed_at=stamp if changed else None, touch=stamp,
                           exists=row is not None,
                           touch_only=not changed and inputs_same)

    out = {"observation_id": oid, "changed": changed, "initial": initial,
           "recorded": False, "revision_id": None, "revision_no": rev_no,
           "same_day_revision_of": None,
           "computed_at": stamp if (changed or row is None) else _row_get(row, "computed_at"),
           "attempted_at": stamp, "inputs_same": inputs_same,
           "input_changed": (not inputs_same) and (prev_hash is not None or new_hash is not None),
           "input_hash": new_hash, "prev_input_hash": prev_hash,
           "reason": reason, "inputs_version": inputs_version,
           "trail_table": REVISION_TABLE in _tables(conn)}
    if not changed or not out["trail_table"]:
        return out

    rev_cols = _cols(conn, REVISION_TABLE)
    same_day = None
    supersedes_id = supersedes
    prev_rev = conn.execute(
        "SELECT revision_id, computed_at FROM %s WHERE observation_id=?"
        " AND revision_no < ? ORDER BY revision_no DESC, rowid DESC LIMIT 1" % REVISION_TABLE,
        (oid, rev_no)).fetchone()
    if prev_rev is not None:
        supersedes_id = supersedes_id or prev_rev[0]
        if str(prev_rev[1] or "")[:10] == stamp[:10]:
            same_day = prev_rev[0]

    revision_id = uuid.uuid4().hex
    values = {
        "revision_id": revision_id, "observation_id": oid,
        "cohort_id": key[0] if key else None, "fcode": key[1] if key else None,
        "horizon_days": key[2] if key else None, "revision_no": rev_no,
        "is_initial": 1 if initial else 0,
        "prev_status": prev_canon.get("status") if prev_canon else None,
        "new_status": new_canon.get("status"),
        "prev_value": (json.dumps(prev_canon, ensure_ascii=False, sort_keys=True)
                       if prev_canon else None),
        "new_value": json.dumps(new_canon, ensure_ascii=False, sort_keys=True),
        "prev_return_pct": prev_canon.get("total_return_pct") if prev_canon else None,
        "new_return_pct": new_canon.get("total_return_pct"),
        "inputs_version": inputs_version, "computed_at": stamp, "reason": reason,
        "publication_id": publication_id, "same_day_revision_of": same_day,
        # F-109：这一版修订是按什么口径、什么配置、哪批输入算出来的。
        "formula_contract": formula_contract, "config_hash": config_hash,
        "input_hash": new_hash, "prev_input_hash": prev_hash,
        "trigger": trigger or reason, "supersedes_revision_id": supersedes_id,
        # 0069 的列名，与 input_hash 同值（旧读端继续可用）。
        "new_input_hash": new_hash,
    }
    use = [(k, v) for k, v in values.items() if k in rev_cols]
    conn.execute(
        "INSERT INTO %s(%s) VALUES(%s)" % (
            REVISION_TABLE, ", ".join(k for k, _ in use), ", ".join("?" * len(use))),
        tuple(v for _, v in use))
    out.update({"recorded": True, "revision_id": revision_id,
                "same_day_revision_of": same_day,
                "supersedes_revision_id": supersedes_id})
    return out


def create_cohort(conn, cfg, run_id: str, business_date: str | None = None,
                  publication_id: str | None = None, source: str = "live") -> dict[str, Any]:
    run = conn.execute("SELECT * FROM screen_run WHERE run_id=?", (run_id,)).fetchone()
    if run is None:
        raise ValueError("run_id 不存在: %s" % run_id)
    business_date = business_date or (run["business_date"] or "")
    if not business_date:
        business_date = conn.execute(
            "SELECT MAX(nav_date) FROM fund_nav_daily").fetchone()[0] or db.today_cn()

    picks = conn.execute(
        "SELECT p.fcode, p.board, p.formal_score, d.style_code"
        " FROM screen_pick p LEFT JOIN screen_decision d"
        "   ON d.run_id = p.run_id AND d.fcode = p.fcode"
        " WHERE p.run_id = ? AND p.board IN (?,?)", (run_id,) + FORMAL_BOARDS).fetchall()
    formal = [dict(r) for r in picks]
    formal_codes = {r["fcode"] for r in formal}

    is_perf = str(run["screen_contract"] or "").startswith(
        "screen-bond-v13-performance")
    if is_perf:
        # 表现规则没有旧 L6C/L7/L8 层级：未入选的可比较代表是 layer_reached='excluded'
        # 且原因只含表现规则失败项（低于中位/回撤超限/年化为正/同类不足）。
        # 数据/资格预排除（无 3 年指标、机构份额、定开、场内等）不作为控制组。
        rule_reasons = {
            "performance_category_too_small", "performance_annual_non_positive",
            "performance_annual_below_median", "performance_mdd_above_cap",
        }
        ctrl = []
        for r in conn.execute(
                "SELECT fcode, style_code, reason_codes_json FROM screen_decision"
                " WHERE run_id=? AND passed=0", (run_id,)).fetchall():
            try:
                reasons = json.loads(r["reason_codes_json"] or "[]")
            except (TypeError, ValueError):
                reasons = []
            if reasons and set(reasons) <= rule_reasons:
                ctrl.append({"fcode": r["fcode"], "style_code": r["style_code"]})
    else:
        ctrl = conn.execute(
            "SELECT d.fcode, d.style_code FROM screen_decision d"
            " WHERE d.run_id = ? AND d.passed = 0 AND d.layer_reached IN (?,?,?)",
            (run_id,) + NON_FORMAL_LAYERS).fetchall()
        ctrl = [dict(r) for r in ctrl]
    formal_codes = {r["fcode"] for r in formal}
    ctrl = [r for r in ctrl if r["fcode"] not in formal_codes]

    # 冻结时点的风险画像：只用 cohort 之前已存在的指标行，绝不看未来
    contract = run["formula_contract"]
    risk: dict[str, tuple[float | None, float | None]] = {}
    for m in conn.execute("SELECT fcode, vol_dec, mdd_dec FROM fund_metric"
                          " WHERE period_days = 365 AND formula_contract = ?", (contract,)):
        risk[m["fcode"]] = (m["vol_dec"], m["mdd_dec"])

    neighbors = int(_f(cfg, "control_risk_neighbors", 3))
    by_style: dict[str, list[dict]] = {}
    for r in ctrl:
        by_style.setdefault(r["style_code"] or "bond_pure", []).append(r)

    members: list[dict[str, Any]] = []
    for r in formal:
        members.append({"cohort_id": run_id, "fcode": r["fcode"], "role": "formal",
                        "matched_to": "", "style_code": r["style_code"],
                        "formal_score": r["formal_score"]})
        style = r["style_code"] or "bond_pure"
        pool = by_style.get(style) or []
        if not pool:
            continue
        fv, fm = risk.get(r["fcode"], (None, None))
        scored = []
        for p in pool:
            pv, pm = risk.get(p["fcode"], (None, None))
            if None in (fv, fm, pv, pm):
                dist = 1e6
            else:
                dist = abs(pv - fv) / 0.01 + abs(pm - fm) / 0.01
            scored.append((dist, p["fcode"]))
        scored.sort()
        for _dist, code in scored[:neighbors]:
            members.append({"cohort_id": run_id, "fcode": code, "role": "control_risk",
                            "matched_to": r["fcode"], "style_code": style,
                            "formal_score": None})

    seen: set[tuple] = set()
    for r in ctrl:
        key = (r["fcode"], "control_style")
        if key in seen:
            continue
        seen.add(key)
        members.append({"cohort_id": run_id, "fcode": r["fcode"], "role": "control_style",
                        "matched_to": "", "style_code": r["style_code"],
                        "formal_score": None})

    # D-71：同一 business_date 已有非修订 cohort -> 本轮是同日修订，标 is_revision=1，
    # revision_of 指向首个 cohort。修订 cohort 仍保留（可追溯），但不计入独立样本。
    is_revision, revision_of = 0, None
    has_rev = "is_revision" in _cols(conn, "forward_cohort")
    if has_rev:
        prev = conn.execute(
            "SELECT cohort_id FROM forward_cohort WHERE business_date = ?"
            " AND COALESCE(is_revision, 0) = 0 ORDER BY created_at, rowid LIMIT 1",
            (business_date,)).fetchone()
        if prev is not None and prev[0] != run_id:
            is_revision, revision_of = 1, prev[0]

    freeze = {"formula_contract": contract, "risk_free_rate": (cfg.get("risk", default={}) or {}).get("risk_free_rate"),
              "config_hash": run["config_hash"], "code_version": run["code_version"],
              "formal": len(formal), "control_style": sum(1 for m in members if m["role"] == "control_style"),
              "control_risk": sum(1 for m in members if m["role"] == "control_risk"),
              "frozen_at": db.now_iso(), "source": source,
              "is_revision": is_revision, "revision_of": revision_of}

    if has_rev:
        conn.execute(
            "INSERT OR REPLACE INTO forward_cohort(cohort_id, run_id, publication_id, business_date,"
            " source, strategy_version, formula_contract, universe_count, investable_count,"
            " freeze_json, created_at, is_revision, revision_of)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, run_id, publication_id, business_date, source,
             str(run["profile"]), contract, int(run["universe_count"] or 0),
             int(run["base_pass_count"] or 0), json.dumps(freeze, ensure_ascii=False),
             freeze["frozen_at"], is_revision, revision_of))
    else:
        conn.execute(
            "INSERT OR REPLACE INTO forward_cohort(cohort_id, run_id, publication_id, business_date,"
            " source, strategy_version, formula_contract, universe_count, investable_count,"
            " freeze_json, created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (run_id, run_id, publication_id, business_date, source,
             str(run["profile"]), contract, int(run["universe_count"] or 0),
             int(run["base_pass_count"] or 0), json.dumps(freeze, ensure_ascii=False), freeze["frozen_at"]))
    conn.executemany(
        "INSERT OR REPLACE INTO forward_member(cohort_id, fcode, role, matched_to, style_code,"
        " formal_score) VALUES(:cohort_id, :fcode, :role, :matched_to, :style_code, :formal_score)",
        members)
    conn.commit()
    return {"cohort_id": run_id, "business_date": business_date, "members": len(members),
            "formal": len(formal), "control_style": freeze["control_style"],
            "control_risk": freeze["control_risk"], "source": source,
            "is_revision": is_revision, "revision_of": revision_of}


def _series(conn, fcode: str, start: str, end: str) -> list[dict]:
    cols = {r[1] for r in conn.execute("PRAGMA table_info(fund_nav_daily)")}
    acc_expr = "acc_nav" if "acc_nav" in cols else "NULL AS acc_nav"
    return [dict(r) for r in conn.execute(
        "SELECT nav_date, unit_nav, " + acc_expr + ", growth_pct FROM fund_nav_daily"
        " WHERE fcode = ? AND nav_date > ? AND nav_date <= ? ORDER BY nav_date",
        (fcode, start, end))]


def _chain(rows: list[dict],
           events: dict[str, tuple[float, float]] | None = None,
           meta: dict[str, Any] | None = None
           ) -> tuple[float | None, float | None, int]:
    """返回 (total_return_pct, mdd_dec, max_gap_days)。

    直接复用生产 `_return_series_precise`，禁止在 forward 里维护第二套事件公式。
    2026.12.5：同时继承主指标的有效性合同 —— 窗口内出现未确认步骤（异常台阶/冲突拆分）
    时不出数（返回 None），由 `_observe` 标为 unverifiable；旧实现跳过后照算，
    013835 的 +221% 异常台阶被当成真实收益。
    """
    from .metrics import window as _window_mod
    from .metrics.window import _return_series_precise, NavRow
    nav = [NavRow(str(r["nav_date"]), r.get("unit_nav"), r.get("acc_nav"),
                  r.get("growth_pct")) for r in rows]
    win = _window_mod.Window(period_days=0, rows=nav, anchor_date=None,
                             end_date=(nav[-1].nav_date if nav else ""),
                             start_date=(nav[0].nav_date if nav else ""))
    rets, _dates, _base, _recon, _dropped = _return_series_precise(
        nav, None, events or {}, win)
    max_gap = 0
    for a, b in zip(nav, nav[1:]):
        try:
            max_gap = max(max_gap, (date.fromisoformat(b.nav_date) - date.fromisoformat(a.nav_date)).days)
        except ValueError:
            pass
    if win.unconfirmed_steps:
        if meta is not None:
            meta["unconfirmed_steps"] = int(win.unconfirmed_steps)
        return None, None, max_gap
    if not rets:
        return None, None, max_gap
    wealth = 1.0
    peak = 1.0
    mdd = 0.0
    for r in rets:
        wealth *= 1.0 + r
        peak = max(peak, wealth)
        if peak > 0:
            mdd = max(mdd, 1.0 - wealth / peak)
    return (wealth - 1.0) * 100.0, mdd, max_gap


def _input_hash(fcode: str, horizon: int, rows: list[dict], *, version: str | None,
                min_ratio: float, window: dict, cohort_inputs: dict,
                events: str | None, fees: str | None) -> str:
    """观察的实际输入指纹（F-109）。

    必须覆盖**真实输入**，否则"同 hash"会被误读成"同输入"：
    - 净值序列：nav_date + unit_nav + growth_pct（_chain 真正消费的三列）；
    - 公司行为：该基金事件快照 digest（改写收益链的外部事实）；
    - 费用：费率快照 digest + 是否已扣费的口径标记（当前口径不扣费，标记写死）；
    - 频率/窗口/可执行日期规则：起算规则、target、grace、最小点数比例与期望点数；
    - 口径与配置：contract / formula_contract / config_hash / code_version / 无风险利率；
    - inputs_version：这次用的是哪一版输入（publication_id / run_id）。

    历史 218,064 行的 input_hash 是 NULL（0069 之前没有该字段），那是 unknown，
    不是"无输入"；本函数只给**当次真实计算**生成指纹，不承担回填。
    """
    payload = {
        "contract": FORWARD_CONTRACT,
        "cohort": cohort_inputs,
        "window": window,
        "fcode": fcode,
        "horizon_days": int(horizon),
        "min_ratio": min_ratio,
        "inputs_version": version,
        "events": events,
        "fees": {"model": "gross_no_fee_deduction", "digest": fees},
        "rows": [[str(r.get("nav_date") or "")[:10], r.get("unit_nav"),
                  r.get("acc_nav"), r.get("growth_pct")] for r in rows],
    }
    return _digest(payload)


def _observe(conn, cohort: dict, fcode: str, horizon: int, min_ratio: float,
             grace_days: int, rows: list[dict] | None = None,
             today: str | None = None) -> dict[str, Any]:
    start = cohort["business_date"][:10]
    try:
        target = (date.fromisoformat(start) + timedelta(days=horizon)).isoformat()
    except ValueError:
        return {"status": "not_ready", "reason_code": "bad_business_date"}
    today = today or db.today_cn()
    if rows is None:
        rows = _series(conn, fcode, start, target)
    if not rows:
        return {"status": "not_ready", "reason_code": "no_nav_after_cohort"}
    end = rows[-1]["nav_date"]
    lag = (date.fromisoformat(target) - date.fromisoformat(end)).days
    try:
        from .metrics import totalreturn as tr
        ev = tr.load_events(conn, fcode, start, target)
    except Exception:                    # noqa: BLE001
        ev = {}
    chain_meta: dict[str, Any] = {}
    total, mdd, max_gap = _chain(rows, ev, chain_meta)
    expected = max(3, int(round(horizon * 252.0 / 365.0 * min_ratio)))
    base = {"start_date": rows[0]["nav_date"], "end_date": end, "n_obs": len(rows),
            "max_gap_days": max_gap, "start_lag_days":
                (date.fromisoformat(rows[0]["nav_date"]) - date.fromisoformat(start)).days,
            "total_return_pct": total, "mdd_dec": mdd}
    if target > today:
        base.update({"status": "not_ready", "reason_code": "horizon_not_elapsed",
                     "total_return_pct": None, "mdd_dec": None})
        return base
    if lag > grace_days:
        base.update({"status": "unverifiable", "reason_code": "nav_stopped_%dd" % lag,
                     "total_return_pct": None, "mdd_dec": None})
        return base
    if len(rows) < expected:
        base.update({"status": "not_ready", "reason_code": "insufficient_points_%d<%d" % (len(rows), expected),
                     "total_return_pct": None, "mdd_dec": None})
        return base
    if total is None:
        # 2026.12.5：收益链无法确认（未确认步骤）或无法还原，不产生 matured 数值。
        reason = ("unconfirmed_steps_%d" % int(chain_meta.get("unconfirmed_steps") or 0)
                  if chain_meta.get("unconfirmed_steps") else "no_return_series")
        base.update({"status": "unverifiable", "reason_code": reason,
                     "total_return_pct": None, "mdd_dec": None})
        return base
    years = horizon / 365.25
    annual = None
    if total is not None and years > 0:
        annual = (1.0 + total / 100.0) ** (1.0 / years) - 1.0
    base.update({"status": "matured", "reason_code": None, "annual_dec": annual})
    return base


def evaluate(conn, cfg, cohort_id: str | None = None, *, due_only: bool = False,
             today: str | None = None, inputs_version: str | None = None,
             reason: str | None = None) -> dict[str, Any]:
    """评估 cohort。

    `due_only=True` 是日常路径：只处理**已经到期**的 horizon，并跳过已 matured 的行。
    历史缺陷（F-67）：daily 只评估"刚建立的 cohort"，而刚建立的 cohort 必然拿不到
    business_date 之后的净值，于是全部停留在 not_ready/no_nav_after_cohort，永不成熟。

    §8 留痕：所有写入都走 record_revision。`inputs_version` 记"这次用的是哪一版输入"
    （缺省取 cohort 自己的 publication_id，再退 run_id），`reason` 记触发原因
    （缺省按路径取 cohort_freeze / due_only_refresh）。判定口径不变，只加留痕。
    """
    horizons = [int(h) for h in _f(cfg, "horizons_days", [30, 90, 180, 365])]
    min_ratio = float(_f(cfg, "min_points_ratio", 0.8))
    grace = int(_f(cfg, "grace_days", 10))
    today_s = today or db.today_cn()
    today_d = date.fromisoformat(today_s)
    if cohort_id:
        cohorts = [dict(r) for r in conn.execute("SELECT * FROM forward_cohort WHERE cohort_id=?",
                                                 (cohort_id,))]
    else:
        cohorts = [dict(r) for r in conn.execute("SELECT * FROM forward_cohort ORDER BY created_at")]
    counts = {"matured": 0, "not_ready": 0, "unverifiable": 0}
    skipped = {"horizon_not_due": 0, "already_matured": 0, "bad_cohort_date": 0}
    revisions = unchanged = trail_missing = 0
    fingerprint_updates = idempotent = 0
    member_rows = distinct_members = 0
    # 外部输入（公司行为 / 费率）整表读一次，按 fcode 建指纹映射；缺表时为空。
    aux = _aux_inputs(conn)
    for co in cohorts:
        try:
            base_d = date.fromisoformat(str(co["business_date"])[:10])
        except (TypeError, ValueError):
            skipped["bad_cohort_date"] += 1
            continue
        targets = {h: base_d + timedelta(days=h) for h in horizons}
        due = [h for h in horizons if (targets[h] <= today_d)] if due_only else list(horizons)
        skipped["horizon_not_due"] += len(horizons) - len(due)
        if not due:
            continue
        # F-106：member 行按 (cohort,fcode,role,matched_to) 存，同一基金可能多行。
        # 经济观察的键是 (cohort, fcode, horizon)，所以先按 fcode 收敛，避免同一观察
        # 被重算 N 次（最高重数 39）、counts 被放大、_series 被重复查 N 次。
        members: list[dict] = []
        _seen: dict[str, dict] = {}
        for r in conn.execute(
                "SELECT fcode, role FROM forward_member WHERE cohort_id=?", (co["cohort_id"],)):
            member_rows += 1
            m = _seen.get(r["fcode"])
            if m is None:
                m = _seen[r["fcode"]] = {"fcode": r["fcode"], "role": r["role"], "roles": []}
                members.append(m)
            if r["role"] not in m["roles"]:
                m["roles"].append(r["role"])
        distinct_members += len(members)
        done: set[tuple] = set()
        if due_only:
            done = {(r["fcode"], int(r["horizon_days"])) for r in conn.execute(
                "SELECT fcode, horizon_days FROM forward_observation"
                " WHERE cohort_id=? AND status='matured'", (co["cohort_id"],))}
        max_target = max(targets[h] for h in due).isoformat()
        # 一次 cohort 求值共用一个时间戳：同一轮算出来的行，computed_at 应当相同，
        # 否则同一批次的行会散落在不同秒上，审计时反而看不出"这一轮"。
        stamp = db.now_iso()
        version = inputs_version or co.get("publication_id") or co.get("run_id")
        why = reason or ("due_only_refresh" if due_only else "cohort_freeze")
        ctx = _cohort_inputs(co)
        start = str(co["business_date"])[:10]
        for m in members:
            series = _series(conn, m["fcode"], start, max_target)
            ev_digest = aux["events"].get(m["fcode"])
            fee_digest = aux["fees"].get(m["fcode"])
            for h in due:
                if (m["fcode"], h) in done:
                    skipped["already_matured"] += 1
                    continue
                tgt = targets[h].isoformat()
                rows = [r for r in series if r["nav_date"] <= tgt]
                obs = _observe(conn, co, m["fcode"], h, min_ratio, grace, rows=rows, today=today_s)
                # 窗口/可执行日期规则与门槛一起进指纹：改规则 = 换输入，必须换 hash。
                window = {"start_rule": "nav_date > business_date",
                          "end_rule": "nav_date <= business_date + horizon",
                          "start_date": start, "target_date": tgt,
                          "grace_days": grace, "min_points_ratio": min_ratio,
                          "expected_points": _expected_points(h, min_ratio)}
                obs["input_hash"] = _input_hash(
                    m["fcode"], h, rows, version=version, min_ratio=min_ratio,
                    window=window, cohort_inputs=ctx, events=ev_digest, fees=fee_digest)
                counts[obs["status"]] = counts.get(obs["status"], 0) + 1
                trail = record_revision(
                    conn, observation_id(co["cohort_id"], m["fcode"], h), prev=None, new=obs,
                    inputs_version=version, reason=why,
                    publication_id=co.get("publication_id"), computed_at=stamp,
                    formula_contract=ctx["formula_contract"], config_hash=ctx["config_hash"],
                    trigger=why)
                if trail["recorded"]:
                    revisions += 1
                elif trail["changed"]:
                    trail_missing += 1          # 台账表缺失（迁移未应用）：值已落库，但没留痕
                elif trail.get("inputs_same"):
                    idempotent += 1             # 同输入重算：只刷尝试时刻，零写入
                else:
                    unchanged += 1              # 输入变了、结论没变：只更新计算指纹
                    fingerprint_updates += 1
        conn.commit()
    return {"cohorts": len(cohorts), **counts, "skipped": skipped,
            "revisions": revisions, "unchanged": unchanged, "trail_missing": trail_missing,
            "fingerprint_updates": fingerprint_updates, "idempotent": idempotent,
            "member_rows": member_rows, "distinct_members": distinct_members,
            "fanout_suppressed": member_rows - distinct_members}


def _stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0}
    s = sorted(values)
    def pct(p: float) -> float:
        k = max(0, min(len(s) - 1, int(round(p * (len(s) - 1)))))
        return round(s[k], 6)
    return {"n": len(s), "median": round(statistics.median(s), 6),
            "mean": round(statistics.fmean(s), 6), "p25": pct(0.25), "p10": pct(0.10),
            "worst": round(s[0], 6), "best": round(s[-1], 6)}


def summary(conn, cohort_id: str | None = None, *,
            include_revisions: bool = False) -> dict[str, Any]:
    """前瞻汇总。默认排除同日修订 cohort（D-71）：修订不是新的独立预测样本。"""
    if cohort_id:
        cohorts = [dict(r) for r in conn.execute("SELECT * FROM forward_cohort WHERE cohort_id=?",
                                                 (cohort_id,))]
    else:
        cohorts = [dict(r) for r in conn.execute(
            "SELECT * FROM forward_cohort WHERE 1=1" + ("" if include_revisions else _revision_filter(conn))
            + " ORDER BY created_at")]
    out: list[dict[str, Any]] = []
    # Stage 6.14 §8：matured 不等于终值。1,722/26,862 条成熟观测在重算后数值变化，
    # 所以汇总必须同时暴露留痕规模与最近一次重算时间，否则前端会把它当定论。
    rev = {"trail_available": False, "revision_rows": 0, "revised_observations": 0,
           "last_revision_at": None, "last_computed_at": None}
    scope = "" if not cohort_id else " WHERE cohort_id=?"
    scope_args: tuple = () if not cohort_id else (cohort_id,)
    try:
        row = conn.execute(
            "SELECT COUNT(*), COUNT(DISTINCT observation_id), MAX(computed_at)"
            " FROM forward_observation_revision" + scope, scope_args).fetchone()
        # F-108：台账 computed_at 是**修订发生时刻** → last_revision_at；observation 的
        # computed_at 是**当前值产生时刻**。同名不同义，所以这里不再拿台账时间冒充
        # last_computed_at：那个键改读观察侧的真实重算时间（下方单独查）。
        rev.update({"trail_available": True, "revision_rows": row[0] or 0,
                    "revised_observations": row[1] or 0, "last_revision_at": row[2]})
    except Exception:                                          # noqa: BLE001
        pass
    try:
        rev["last_computed_at"] = conn.execute(
            "SELECT MAX(last_computed_at) FROM forward_observation" + scope,
            scope_args).fetchone()[0]
    except Exception:                                          # noqa: BLE001
        pass
    matured_formal_total = 0
    months: set[str] = set()
    excess_positive = False
    today = date.fromisoformat(db.today_cn())
    # F-105：三个口径必须能分别对账，混成一个数字就是这次 23,428 行差额的来源。
    #   member_rows            forward_member 的真实行数（含多 role / 多 matched_to）
    #   distinct_member        (cohort,fcode) 去重后的成员数 = 经济主体数
    #   observation_rows       经济观察行数（PK 唯一，等于 distinct_observation）
    #   joined_rows_legacy     旧 JOIN 写法会读到的行数（= 成员行数放大后）
    recon = {"cohorts": len(cohorts), "member_rows": 0, "distinct_member": 0,
             "observation_rows": 0, "distinct_observation": 0,
             "joined_rows_legacy": 0, "fanout_excess_rows": 0,
             "rows_without_member": 0, "multi_role_observations": 0,
             "matured_observations": 0, "matured_formal_observations": 0,
             "role_observations": {"formal": 0, "control_style": 0, "control_risk": 0},
             "cohorts_with_matured": 0}
    matured_cohorts: set[str] = set()
    for co in cohorts:
        horizons = [r[0] for r in conn.execute(
            "SELECT DISTINCT horizon_days FROM forward_observation WHERE cohort_id=?"
            " ORDER BY horizon_days", (co["cohort_id"],))]
        mcount = {r["fcode"]: int(r["n"] or 0) for r in conn.execute(
            "SELECT fcode, COUNT(*) AS n FROM forward_member WHERE cohort_id=?"
            " GROUP BY fcode", (co["cohort_id"],))}
        recon["member_rows"] += sum(mcount.values())
        recon["distinct_member"] += len(mcount)
        for h in horizons:
            # F-105：原来这里 JOIN forward_member，一个观察会被成员的每一行复制一次
            # （201,192 唯一观察 → 224,620 JOIN 行，+11.2%）。观察本身已带 cohort/fcode/
            # horizon，角色是**关系**不是观察的属性，因此单独取角色集合再按观察聚合。
            rows = [dict(r) for r in conn.execute(
                "SELECT o.* FROM forward_observation o"
                " WHERE o.cohort_id = ? AND o.horizon_days = ?", (co["cohort_id"], h))]
            roles = _member_roles(conn, co["cohort_id"])
            for r in rows:
                # 一个 fcode 可以同时是 formal 与对照（或多条 matched_to）：roles 保留全集，
                # 统计时每个角色各计一次，但**观察本身只算一条**（F-105 的核心）。
                r["roles"] = roles.get(r["fcode"]) or set()
                r["role"] = "formal" if "formal" in r["roles"] else (
                    "control_style" if "control_style" in r["roles"] else
                    ("control_risk" if "control_risk" in r["roles"] else None))
            joined = sum(mcount.get(r["fcode"], 0) for r in rows)
            no_member = sum(1 for r in rows if not mcount.get(r["fcode"]))
            multi_role = sum(1 for r in rows if len(r["roles"]) > 1)
            role_n = {k: sum(1 for r in rows if k in r["roles"])
                      for k in ("formal", "control_style", "control_risk")}
            formal = [r["total_return_pct"] for r in rows
                      if "formal" in r["roles"] and r["status"] == "matured" and r["total_return_pct"] is not None]
            style = [r["total_return_pct"] for r in rows
                     if "control_style" in r["roles"] and r["status"] == "matured" and r["total_return_pct"] is not None]
            risk = [r["total_return_pct"] for r in rows
                    if "control_risk" in r["roles"] and r["status"] == "matured" and r["total_return_pct"] is not None]
            f_stats, s_stats, r_stats = _stats(formal), _stats(style), _stats(risk)
            excess = None
            if f_stats.get("n") and s_stats.get("n"):
                excess = round(f_stats["median"] - s_stats["median"], 6)
                if excess > 0:
                    excess_positive = True
            win = None
            if formal and style:
                base = statistics.median(style)
                win = round(100.0 * sum(1 for v in formal if v > base) / len(formal), 2)
            if f_stats.get("n"):
                matured_formal_total += f_stats["n"]
                months.add(str(co["business_date"])[:7])
            try:
                target = (date.fromisoformat(str(co["business_date"])[:10])
                          + timedelta(days=h))
            except ValueError:
                target = None
            elapsed = ((today - date.fromisoformat(str(co["business_date"])[:10])).days
                       if target else 0)
            out.append({"cohort_id": co["cohort_id"], "business_date": co["business_date"],
                        "source": co["source"], "horizon_days": h,
                        "formal": f_stats, "control_style": s_stats, "control_risk": r_stats,
                        "excess_median_pct": excess, "excess_win_rate_pct": win,
                        "maturity_date": target.isoformat() if target else None,
                        "days_to_maturity": (target - today).days if target else None,
                        "progress_pct": (max(0.0, min(100.0, round(100.0 * elapsed / h, 1)))
                                         if target and h > 0 else None),
                        "status_counts": {s: sum(1 for r in rows if r["status"] == s)
                                          for s in ("matured", "not_ready", "unverifiable")},
                        "revised_observations": sum(1 for r in rows
                                                    if (r.get("revision_no") or 0) > 0),
                        # 三口径对账（F-105）：观察行 / 去重成员 / 旧 JOIN 行数并列给出，
                        # 差额就是历史上被放大的行数，不再靠猜。
                        "observation_rows": len(rows),
                        "distinct_observation": len(rows),
                        "distinct_member": len(roles),
                        "member_rows": sum(mcount.values()),
                        "joined_rows_legacy": joined,
                        "fanout_excess_rows": joined - len(rows),
                        "rows_without_member": no_member,
                        "multi_role_observations": multi_role,
                        "role_observations": role_n})
            recon["observation_rows"] += len(rows)
            recon["distinct_observation"] += len(rows)
            recon["joined_rows_legacy"] += joined
            recon["rows_without_member"] += no_member
            recon["multi_role_observations"] += multi_role
            for k, n in role_n.items():
                recon["role_observations"][k] += n
            matured_n = sum(1 for r in rows if r["status"] == "matured")
            recon["matured_observations"] += matured_n
            if matured_n:
                matured_cohorts.add(co["cohort_id"])
    if not cohorts:
        level = 0
    elif matured_formal_total == 0:
        level = 1
    elif len(months) >= 12 and matured_formal_total >= 100 and excess_positive:
        level = 3
    else:
        level = 2
    pending = [r for r in out
               if (r.get("status_counts") or {}).get("not_ready")
               and r.get("days_to_maturity") is not None
               and r["days_to_maturity"] >= 0]
    nxt = min(pending, key=lambda r: (r["days_to_maturity"], r["horizon_days"])) if pending else None
    recon["fanout_excess_rows"] = recon["joined_rows_legacy"] - recon["observation_rows"]
    recon["matured_formal_observations"] = matured_formal_total
    recon["cohorts_with_matured"] = len(matured_cohorts)
    recon["revision_rows"] = rev["revision_rows"]
    recon["note"] = ("member_rows 是 forward_member 真实行数（多 role / 多 matched_to 各占一行），"
                     "distinct_member 是 (cohort,fcode) 去重后的经济主体数，"
                     "observation_rows 是 forward_observation 行数（PK 唯一）。"
                     "旧实现 JOIN forward_member 会读到 joined_rows_legacy 行，"
                     "差额 fanout_excess_rows 就是被重复计数的行；合法多角色不清洗、不唯一化。")
    return {"evidence_level": level, "evidence_label": "LEVEL_%d" % level,
            "cohorts": len(cohorts), "matured_formal_observations": matured_formal_total,
            "matured_observations": recon["matured_observations"],
            "cohorts_with_matured": recon["cohorts_with_matured"],
            "distinct_decision_months": len(months), "rows": out, "revisions": rev,
            "reconciliation": recon,
            "next_maturity_date": nxt.get("maturity_date") if nxt else None,
            "next_maturity_days": nxt.get("days_to_maturity") if nxt else None,
            "next_maturity_horizon_days": nxt.get("horizon_days") if nxt else None,
            "note": "LEVEL_3 需 ≥12 个不同决策月份的成熟 180 天 cohort 且 ≥100 个独立样本；"
                    "LEVEL_4 需费后净收益验证，本阶段不宣称。"}

def cohort_list(conn, limit: int = 20) -> list[dict[str, Any]]:
    """cohort 一览：前端"前瞻验证"页与验收都用它看每个 cohort 的成员与观测状态。"""
    out: list[dict[str, Any]] = []
    for co in conn.execute(
            "SELECT * FROM forward_cohort ORDER BY created_at DESC, rowid DESC LIMIT ?", (limit,)):
        cid = co["cohort_id"]
        members = {r["role"]: r["n"] for r in conn.execute(
            "SELECT role, COUNT(*) AS n FROM forward_member WHERE cohort_id=? GROUP BY 1", (cid,))}
        member_rows = sum(members.values())
        distinct_members = conn.execute(
            "SELECT COUNT(DISTINCT fcode) FROM forward_member WHERE cohort_id=?",
            (cid,)).fetchone()[0] or 0
        obs = {r["status"]: r["n"] for r in conn.execute(
            "SELECT status, COUNT(*) AS n FROM forward_observation WHERE cohort_id=? GROUP BY 1",
            (cid,))}
        horizons = [r[0] for r in conn.execute(
            "SELECT DISTINCT horizon_days FROM forward_observation WHERE cohort_id=? ORDER BY 1",
            (cid,))]
        out.append({"cohort_id": cid, "run_id": co["run_id"],
                    "publication_id": co["publication_id"],
                    "business_date": co["business_date"], "source": co["source"],
                    "is_revision": int(co["is_revision"]) if "is_revision" in co.keys() else 0,
                    "revision_of": co["revision_of"] if "revision_of" in co.keys() else None,
                    "universe_count": co["universe_count"],
                    "investable_count": co["investable_count"],
                    "members": members, "member_rows": member_rows,
                    "distinct_members": distinct_members,
                    "observations": obs, "horizons": horizons,
                    "created_at": co["created_at"]})
    return out
