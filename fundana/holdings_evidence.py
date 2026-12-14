"""F-110 / D-120：债券持仓披露的**深度、版本与身份**证据（缺失不等于 0，猜测不等于事实）。

季报只披露**前五名**债券投资明细；半年报/年报才披露全部债券明细。旧风险门把
"披露集合" 当完整组合用 —— 某类别没出现就被算成 0。2026Q3 的 F-72 跨期污染清理
把 016662 的转债行删掉后，PURE_CONVERTIBLE_BLOCK(5.0) 直接从 block 变 pass；
2026-12-12 的一次快照重灌又把 016662 从 14 行/71.40% 写成 5 行/20.68%，风险信号
（集中度、单券暴露、信用/利率结构）整体消失而资格照过。本模块把这类"证据不足"
从 warn 升级为可隔离资格的三态证据。

## 披露口径（scope）

* full          —— 披露合计对得上债券占净比（≥85%），或行数>5 且合计≥90；
                   完整披露可以直接证伪"没有该类别"。
* top5          —— 只有前五大（季报），合计远低于债券占净比。
* top10         —— 6–10 行，仍不是完整组合。
* partial_deep  —— >10 行但合计仍对不上债券占净比（跨期混写/只披露大额）。
* unknown       —— 没有资产配置可对照，无法判定覆盖比例。
* suspect_sum   —— 合计>110%，跨期混写/重复，**不能**当披露口径用（不是 scope，是拒收）。

## 版本（version / available_at / content_hash）

同一报告期可能被重灌多次（修复、供应商修订、快照回滚）。`fund_holding_disclosure`
保存"当前版本"，`fund_holding_disclosure_version` 追加保存每一版；每版都带
`version`、`available_at`、`content_hash`、`source`。evidence() 取 **as_of 时点
最新可用**的那一版，并在返回值里写明用的是哪一版；若当前行与该版本对不上
（行数/合计/hash 不一致），说明历史版本已被覆盖且无法重建 —— 直接判
`version_unavailable`，不拿新行冒充旧版。

## 债券身份（identity）

`bond_type` 不能靠"名字里没有关键词就默认信用债"来断定（旧 bond_kind 的兜底）。
`fund_holding_bond_identity` 显式登记已知身份；未登记且名称里没有确定性关键词的
债券一律记为 **unknown**，并按"最坏情况"判定它会不会改变某个硬门结论：

    worst_case = 已确认该类占比 + unknown 占比

只有当 worst_case 越过该维度的 block 阈值时，才输出 `insufficient_identity`；
越不过去时是 `bounded_unknown`（不确定但不可能翻转结论）。这样既不放过未知，
也不因为一只未登记债券把整批基金判死。

## 资格（eligibility）

`eligibility()` 把上面的证据压成 `qualified / insufficient` 与四个最小字段：
`holdings_scope`、`holdings_coverage_pct`、`holdings_identity_state`、
`holdings_evidence_quality`。筛选引擎用它隔离资格 —— 不是只加一个 warn 旗标。
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date, timedelta
from typing import Any, Callable

from .disclosure import disclosure_lag_days, period_end

# ── scope ────────────────────────────────────────────────────
SCOPE_FULL = "full"
SCOPE_TOP10 = "top10"
SCOPE_TOP5 = "top5"
SCOPE_PARTIAL_DEEP = "partial_deep"
SCOPE_UNKNOWN = "unknown"
SCOPE_SUSPECT = "suspect_sum"          # 拒收状态，不是 scope 取值

# 兼容 0068 台账历史值 / 旧测试 / 旧 API 的常量名（值已归一到新口径）
SCOPE_COMPLETE = SCOPE_FULL
SCOPE_PARTIAL = SCOPE_TOP5
SCOPE_UNKNOWN_LEGACY = "unknown_scope"

SCOPE_VALUES = (SCOPE_FULL, SCOPE_TOP10, SCOPE_TOP5, SCOPE_PARTIAL_DEEP, SCOPE_UNKNOWN)
LEGACY_SCOPE_MAP = {
    "complete": SCOPE_FULL,
    "full": SCOPE_FULL,
    "top5_partial": SCOPE_TOP5,
    "top5": SCOPE_TOP5,
    "top10": SCOPE_TOP10,
    "partial_deep": SCOPE_PARTIAL_DEEP,
    "unknown_scope": SCOPE_UNKNOWN,
    "unknown": SCOPE_UNKNOWN,
    "suspect_sum": SCOPE_SUSPECT,
}

COMPLETE_RATIO = 0.85      # 合计/债券占净比 ≥ 85% 视为完整披露
SUSPECT_SUM = 110.0        # 合计 > 110% 视为跨期混写/重复
DEFAULT_MAX_AGE_DAYS = 270
DEFAULT_LOOKBACK = 4       # 最近 4 个报告期（一年）

CLASSES = ("convertible", "rate", "credit", "other", "unknown")

KindFn = Callable[[str, Any], str]

# ── 身份 ─────────────────────────────────────────────────────
IDENTITY_RESOLVED = "resolved"
IDENTITY_DERIVED = "derived_name"
IDENTITY_UNKNOWN = "unknown"

# 与 risk_gate 保持同口径；这里重复一份是为了避免 holdings_evidence ←→ risk_gate
# 的循环导入。tests/test_stage618_holdings.py 有一条漂移守卫测试逐项比对。
CAPITAL_WORDS = ("二级资本债", "二级资本", "二级", "永续债", "资本债")
RATE_WORDS = ("国债", "地方政府债", "地方债", "政金债", "国开", "农发",
              "进出口", "进出", "口行", "政策性金融债")
# 券种形态词：中期票据/短融/PPN/企业债/公司债 这类**工具形态**本身就排除了转债，
# 因此按形态判信用债不是"猜类别"，而是形态事实（MTN 不可能是可转债）。名称里
# 连形态词都没有的（如"18进出10"）才是真正的未知，必须留在 unknown。
FORM_WORDS = ("中期票据", "短期融资券", "超短期融资券", "企业债", "公司债", "次级债")
FORM_PAT = re.compile(r"(MTN|PPN|SCP|CP)\d", re.IGNORECASE)

# 资格判定用到的硬门阈值（纯债口径）。引擎按风格换成增强债口径后传入。
DEFAULT_LIMITS = {
    "convertible_block": 5.0,
    "credit_issuer_block": 25.0,
    "credit_top3_block": 45.0,
    "top1_block": 25.0,
    "top10_block": 90.0,
}

QUALITY_QUALIFIED = "qualified"
QUALITY_LIMITED = "limited"
QUALITY_INSUFFICIENT = "insufficient"

IDENTITY_STATE_RESOLVED = "resolved"
IDENTITY_STATE_BOUNDED = "bounded_unknown"
IDENTITY_STATE_INSUFFICIENT = "insufficient_identity"


# ── sqlite helpers ───────────────────────────────────────────
def _has_table(conn, name: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _cols(conn, table: str) -> set:
    try:
        return {r[1] for r in conn.execute("PRAGMA table_info(%s)" % table).fetchall()}
    except Exception:
        return set()


def _dicts(cur) -> list:
    names = [d[0] for d in (cur.description or [])]
    return [dict(zip(names, row)) for row in cur.fetchall()]


def _scope_class(value) -> str:
    """把任意历史 scope 值归一到 full/top10/top5/partial_deep/unknown。"""
    return LEGACY_SCOPE_MAP.get(str(value or "").strip(), SCOPE_UNKNOWN)


def _depth_from_rows(n_holdings) -> str:
    n = int(n_holdings or 0)
    if n <= 0:
        return SCOPE_UNKNOWN
    if n <= 5:
        return SCOPE_TOP5
    if n <= 10:
        return SCOPE_TOP10
    return SCOPE_PARTIAL_DEEP


def classify_scope(n_holdings: int, sum_pct, bond_alloc_pct=None):
    """返回 (scope, basis)。只按可核对的数字判定，不猜数据来源。

    scope 取值：full / top10 / top5 / partial_deep / unknown；
    suspect_sum 是拒收状态（合计>110），调用方必须跳过该期。
    """
    if not n_holdings or sum_pct is None:
        return SCOPE_UNKNOWN, "no_rows"
    if sum_pct > SUSPECT_SUM:
        return SCOPE_SUSPECT, "sum=%.2f>110" % sum_pct
    if bond_alloc_pct and bond_alloc_pct > 0:
        ratio = sum_pct / bond_alloc_pct
        if ratio >= COMPLETE_RATIO:
            return SCOPE_FULL, "sum/alloc=%.3f" % ratio
        return _depth_from_rows(n_holdings), "sum/alloc=%.3f,rows=%d" % (ratio, n_holdings)
    if n_holdings > 5 and sum_pct >= 90.0:
        return SCOPE_FULL, "rows=%d,sum=%.2f" % (n_holdings, sum_pct)
    return SCOPE_UNKNOWN, "no_alloc,rows=%d" % n_holdings


# ── 版本台账 ─────────────────────────────────────────────────
def _period_versions(conn, fcode: str) -> dict:
    """该基金每期披露的版本链（升序）。旧库没有版本列时按 0068 原样降级。"""
    if not _has_table(conn, "fund_holding_disclosure_version"):
        return {}
    cols = _cols(conn, "fund_holding_disclosure_version")
    sel = ["id", "report_period", "scope", "n_holdings", "sum_pct", "recorded_at"]
    for extra in ("version", "available_at", "content_hash", "scope_class",
                  "depth_class", "items_count", "coverage_pct", "source"):
        if extra in cols:
            sel.append(extra)
    rows = _dicts(conn.execute(
        "SELECT %s FROM fund_holding_disclosure_version WHERE fcode=?"
        " ORDER BY report_period, id" % ",".join(sel), (fcode,)))
    out = {}
    for r in rows:
        period = str(r.get("report_period") or "")
        if not period:
            continue
        r["scope_class"] = _scope_class(r.get("scope_class") or r.get("scope"))
        r["version"] = int(r.get("version") or r.get("id") or 1)
        r["available_at"] = r.get("available_at") or r.get("recorded_at")
        out.setdefault(period, []).append(r)
    for period in out:
        out[period].sort(key=lambda x: (x["version"], x.get("id") or 0))
    return out


def _version_asof(versions, as_of: str):
    """as_of 时点最新可用的一版（available_at <= as_of）。"""
    day = str(as_of)[:10]
    best = None
    for v in versions or []:
        avail = str(v.get("available_at") or "")[:10]
        if avail and avail > day:
            continue
        best = v
    return best


def _src_observed_at(conn, fcode: str, period: str):
    if not _has_table(conn, "src_zqcc_holding"):
        return None
    row = conn.execute(
        "SELECT MAX(observed_at) FROM src_zqcc_holding WHERE code=? AND report_period=?",
        (fcode, period)).fetchone()
    return str(row[0]) if row and row[0] else None


def _version_state(agg: dict, ver) -> str:
    """当前行与 as_of 可用版本是否对得上。"""
    if not ver:
        return "unversioned"
    n = ver.get("n_holdings")
    s = ver.get("sum_pct")
    if n is not None and int(n) != int(agg.get("n") or 0):
        return "mismatch"
    if s is not None and agg.get("sum") is not None and abs(float(s) - float(agg["sum"])) > 0.02:
        return "mismatch"
    return "match"


# ── 行与类别 ─────────────────────────────────────────────────
def _period_aggregates(conn, fcode: str) -> dict:
    rows = conn.execute(
        "SELECT report_period, COUNT(*) AS n, SUM(pct_nav) AS s"
        " FROM fund_holding_bond WHERE fcode=? GROUP BY report_period",
        (fcode,)).fetchall()
    return {str(r[0]): {"n": int(r[1] or 0),
                        "sum": None if r[2] is None else float(r[2])} for r in rows}


def _usable_periods(conn, fcode: str, as_of: str, *, max_age_days: int) -> list:
    """按报告期倒序返回 as_of 时点已经披露、未超龄、且版本可用的报告期。"""
    try:
        day = date.fromisoformat(str(as_of)[:10])
    except ValueError:
        return []
    versions = _period_versions(conn, fcode)
    out = []
    for period, agg in _period_aggregates(conn, fcode).items():
        end = period_end(period)
        if end is None:
            continue
        if end + timedelta(days=disclosure_lag_days(period)) > day:
            continue          # 还没到法定披露日，不能用（防前视）
        age = (day - end).days
        if age > max_age_days:
            continue
        chain = versions.get(period) or []
        ver = _version_asof(chain, as_of)
        if chain and ver is None:
            # 该期有版本台账，但 as_of 时点一版都还没出现：整期不可用。
            # 不能退回 src 侧观测时间——那等于用"后来才知道的内容"冒充当时的口径。
            continue
        available_at = (ver or {}).get("available_at") or _src_observed_at(conn, fcode, period)
        if available_at and str(available_at)[:10] > str(as_of)[:10]:
            continue          # 该版本在 as_of 之后才出现，回测/当日都不能用
        out.append({"report_period": period, "period_end": end.isoformat(),
                    "age_days": age, "n_holdings": agg["n"], "sum_pct": agg["sum"],
                    "version": int((ver or {}).get("version") or 0),
                    "version_source": (ver or {}).get("source") or
                                      ("ledger" if ver else "rows_only"),
                    "available_at": available_at,
                    "content_hash": (ver or {}).get("content_hash"),
                    "version_state": _version_state(agg, ver)})
    out.sort(key=lambda x: x["period_end"], reverse=True)
    return out


def _period_rows(conn, fcode: str, period: str) -> list:
    rows = conn.execute(
        "SELECT bond_code, bond_name, bond_class, pct_nav FROM fund_holding_bond"
        " WHERE fcode=? AND report_period=? AND pct_nav IS NOT NULL",
        (fcode, period)).fetchall()
    return [{"code": r[0] or "", "name": r[1] or "", "stored": r[2], "pct": float(r[3])}
            for r in rows]


def rows_hash(rows) -> str:
    """披露内容指纹：bond_code|bond_name|pct(6dp) 排序后取 sha256。"""
    lines = sorted("%s|%s|%.6f" % (r.get("code") or "", r.get("name") or "",
                                   float(r.get("pct") or 0.0)) for r in rows)
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def record_period(conn, fcode: str, report_period: str, *, observed_at=None,
                  raw_sha256=None, bond_alloc_pct=None, now=None,
                  source="em_zqcc") -> dict:
    """F-110：把 src 侧某一期真实持仓行记成一条披露证据。

    只读 src_zqcc_holding（采集刚落盘的行），按行数与占净比分类范围，
    内容指纹用 bond_code|bond_name|pct(6dp) 排序哈希 —— 同一期被重灌且内容
    未变时 record_disclosure 会判 unchanged，不造版本；内容变了才追加版本。
    """
    if not _has_table(conn, "src_zqcc_holding"):
        return {"written": False, "reason": "no_src_table"}
    if not _has_table(conn, "fund_holding_disclosure"):
        return {"written": False, "reason": "no_ledger_table"}
    rows = conn.execute(
        "SELECT bond_code, bond_name, pct_nav, raw_sha256 FROM src_zqcc_holding"
        " WHERE code=? AND report_period=?", (fcode, report_period)).fetchall()
    if not rows:
        return {"written": False, "reason": "no_rows"}
    n = len(rows)
    vals = [float(r[2]) for r in rows if r[2] is not None]
    sum_pct = round(sum(vals), 4) if vals else None
    sha = raw_sha256 or next((r[3] for r in rows if r[3]), None)
    scope, basis = classify_scope(n, sum_pct, bond_alloc_pct)
    lines = sorted("%s|%s|%.6f" % (r[0] or "", r[1] or "", float(r[2] or 0.0))
                   for r in rows)
    digest = hashlib.sha256(chr(10).join(lines).encode("utf-8")).hexdigest()
    out = record_disclosure(
        conn, fcode, report_period, scope=scope, n_holdings=n, sum_pct=sum_pct,
        bond_alloc_pct=bond_alloc_pct, observed_at=observed_at or _src_observed_at(
            conn, fcode, report_period), raw_sha256=sha, basis=basis, now=now,
        content_hash=digest, source=source)
    out["scope"] = scope
    out["basis"] = basis
    out["n_holdings"] = n
    out["sum_pct"] = sum_pct
    return out


# ── 债券身份 ─────────────────────────────────────────────────
def _name_anchor(name):
    """名称里的确定性关键词 → 类别；没有关键词返回 None（不许兜底成信用债）。"""
    n = str(name or "")
    if "转债" in n or re.search(r"转\d", n):
        return "convertible"
    if any(w in n for w in CAPITAL_WORDS):
        return "credit"
    if any(w in n for w in FORM_WORDS) or FORM_PAT.search(n):
        return "credit"
    if any(w in n for w in RATE_WORDS):
        return "rate"
    return None


def resolve_bond_identity(conn, bond_code, bond_name) -> dict:
    """债券身份：显式登记 > 名称关键词 > unknown（不默认信用债）。"""
    code = str(bond_code or "").strip()
    name = str(bond_name or "").strip()
    if _has_table(conn, "fund_holding_bond_identity"):
        row = None
        if code and name:
            row = conn.execute(
                "SELECT * FROM fund_holding_bond_identity WHERE bond_code=? AND bond_name=?",
                (code, name)).fetchone()
        if row is None and code:
            row = conn.execute(
                "SELECT * FROM fund_holding_bond_identity WHERE bond_code=?"
                " ORDER BY CASE identity_state WHEN 'resolved' THEN 0 ELSE 1 END LIMIT 1",
                (code,)).fetchone()
        if row is not None:
            d = dict(row)
            state = str(d.get("identity_state") or IDENTITY_UNKNOWN)
            bond_type = d.get("bond_type")
            if state == IDENTITY_RESOLVED and bond_type:
                return {"state": IDENTITY_RESOLVED, "bond_type": bond_type,
                        "issuer": d.get("issuer"), "rating": d.get("rating"),
                        "source": d.get("source"), "record": d}
            if state == IDENTITY_UNKNOWN or not bond_type:
                return {"state": IDENTITY_UNKNOWN, "bond_type": None,
                        "issuer": d.get("issuer"), "rating": d.get("rating"),
                        "candidate_issuer": d.get("candidate_issuer"),
                        "candidate_basis": d.get("candidate_basis"),
                        "source": d.get("source"), "record": d}
    anchor = _name_anchor(name)
    if anchor:
        return {"state": IDENTITY_DERIVED, "bond_type": anchor, "issuer": None,
                "rating": None, "source": "name_keyword", "record": None}
    return {"state": IDENTITY_UNKNOWN, "bond_type": None, "issuer": None,
            "rating": None, "candidate_issuer": None, "source": None, "record": None}


def _row_kind(conn, row: dict, kind: KindFn, cache: dict) -> str:
    key = (row.get("code") or "", row.get("name") or "")
    if key in cache:
        return cache[key]
    info = resolve_bond_identity(conn, key[0], key[1])
    if info["state"] in (IDENTITY_RESOLVED, IDENTITY_DERIVED) and info.get("bond_type"):
        val = str(info["bond_type"])
    elif info["state"] == IDENTITY_UNKNOWN:
        val = "unknown"
    else:
        val = kind(key[1], row.get("stored"))
    cache[key] = val
    return val


def _class_sums(conn, rows, kind: KindFn, cache=None) -> dict:
    cache = cache if cache is not None else {}
    out = dict.fromkeys(CLASSES, 0.0)
    for r in rows:
        k = _row_kind(conn, r, kind, cache)
        out[k] = out.get(k, 0.0) + r["pct"]
    return {k: round(v, 4) for k, v in out.items()}


def identity_summary(conn, rows) -> dict:
    """当前期每只债券的身份状态与未闭环占比。"""
    items = []
    unknown_pct = 0.0
    for r in rows:
        info = resolve_bond_identity(conn, r.get("code"), r.get("name"))
        state = info["state"]
        if state == IDENTITY_UNKNOWN:
            unknown_pct += float(r.get("pct") or 0.0)
        items.append({"bond_code": r.get("code"), "bond_name": r.get("name"),
                      "pct": round(float(r.get("pct") or 0.0), 4),
                      "state": state,
                      "bond_type": info.get("bond_type"),
                      "candidate_issuer": info.get("candidate_issuer"),
                      "source": info.get("source")})
    return {"unknown_pct": round(unknown_pct, 4),
            "unknown_count": sum(1 for x in items if x["state"] == IDENTITY_UNKNOWN),
            "items": items}


# ── 类别权重 ─────────────────────────────────────────────────
def _resolve_classes(conn, fcode: str, usable: list, kind: KindFn) -> dict:
    """类别权重的取数规则（F-110 的核心口径）。

    * 完整披露期给出**精确**值（包括 0 —— 完整披露里没有该类别，就是真的没有）；
    * 部分披露期只能给出**下界**：非零观测计入，缺行不计入（不把缺失当 0）；
    * 完整披露比更早的部分披露更具说服力，因此只采信「不早于最新完整披露期」的
      部分观测；没有完整披露期时，采信窗口内所有部分观测的最大值；
    * 身份未闭环的债券单独计入 unknown，**不并入 credit**。
    返回 {class: {pct, basis: complete|observed|unproven, period}}。
    """
    complete = [p for p in usable if p["scope"] == SCOPE_FULL]
    newest_complete = complete[0] if complete else None
    cache = {}
    out = {}
    for cls in CLASSES:
        exact = None
        if newest_complete is not None:
            val = _class_sums(conn, _period_rows(conn, fcode, newest_complete["report_period"]),
                              kind, cache)[cls]
            exact = (round(val, 4), newest_complete["report_period"])
        observed = None
        for p in usable:
            if p["scope"] == SCOPE_FULL:
                continue
            if newest_complete is not None and p["period_end"] < newest_complete["period_end"]:
                continue
            val = _class_sums(conn, _period_rows(conn, fcode, p["report_period"]),
                              kind, cache)[cls]
            if val > 0 and (observed is None or val > observed[0]):
                observed = (round(val, 4), p["report_period"])
        if exact is not None and (observed is None or exact[0] >= observed[0]):
            out[cls] = {"pct": exact[0], "basis": "complete", "period": exact[1]}
        elif observed is not None:
            out[cls] = {"pct": observed[0], "basis": "observed", "period": observed[1]}
        elif exact is not None:
            out[cls] = {"pct": exact[0], "basis": "complete", "period": exact[1]}
        else:
            out[cls] = {"pct": 0.0, "basis": "unproven", "period": None}
    return out


# ── 证据 ─────────────────────────────────────────────────────
def evidence(conn, fcode: str, as_of: str, *, kind=None, bond_alloc_pct=None,
             max_age_days: int = DEFAULT_MAX_AGE_DAYS,
             lookback: int = DEFAULT_LOOKBACK) -> dict:
    """某只基金在 as_of 时点的持仓证据：口径、版本、覆盖、身份、可证伪性。"""
    kind = kind or (lambda name, stored: stored or "other")
    periods = _usable_periods(conn, fcode, as_of, max_age_days=max_age_days)
    if not periods:
        return {"available": False, "reason": "no_holdings", "periods": [],
                "report_period": None, "scope": None, "classes": {},
                "certified_absence": False, "scope_limited": True,
                "identity_state": IDENTITY_STATE_INSUFFICIENT,
                "identity_unknown_pct": None,
                "evidence_quality": QUALITY_INSUFFICIENT,
                "insufficient_reasons": ["no_holdings"]}
    for p in periods[:lookback]:
        scope, basis = classify_scope(p["n_holdings"], p["sum_pct"], bond_alloc_pct)
        p["scope"], p["basis"] = scope, basis
        p["scope_class"] = _scope_class(scope)
        p["depth_class"] = _depth_from_rows(p["n_holdings"])
    usable = [p for p in periods[:lookback] if p["scope"] != SCOPE_SUSPECT]
    if not usable:
        top = periods[0]
        return {"available": False, "reason": "suspect_holdings", "periods": periods[:lookback],
                "report_period": top["report_period"], "scope": top["scope"], "classes": {},
                "certified_absence": False, "scope_limited": True,
                "n_holdings": top["n_holdings"], "sum_pct": top["sum_pct"],
                "version": top["version"], "available_at": top["available_at"],
                "identity_state": IDENTITY_STATE_INSUFFICIENT,
                "identity_unknown_pct": None,
                "evidence_quality": QUALITY_INSUFFICIENT,
                "insufficient_reasons": ["suspect_sum"]}
    current = usable[0]
    rows = _period_rows(conn, fcode, current["report_period"])
    pcts = sorted((r["pct"] for r in rows), reverse=True)
    latest_complete = current["scope"] == SCOPE_FULL
    classes = _resolve_classes(conn, fcode, usable, kind)
    suspect = [p for p in periods[:lookback] if p["scope"] == SCOPE_SUSPECT]
    ident = identity_summary(conn, rows)
    coverage = None
    if bond_alloc_pct and bond_alloc_pct > 0 and current["sum_pct"] is not None:
        coverage = round(float(current["sum_pct"]) / float(bond_alloc_pct) * 100, 4)
    cur_hash = rows_hash(rows)
    hash_match = None
    if current.get("content_hash"):
        hash_match = (str(current["content_hash"]) == cur_hash)

    return {
        "available": True,
        "report_period": current["report_period"],
        "period_end": current["period_end"],
        "age_days": current["age_days"],
        "scope": current["scope"],
        "scope_class": current["scope_class"],
        "depth_class": current["depth_class"],
        "scope_basis": current["basis"],
        "scope_limited": not latest_complete,
        "n_holdings": current["n_holdings"],
        "items_count": current["n_holdings"],
        "sum_pct": None if current["sum_pct"] is None else round(current["sum_pct"], 2),
        "bond_alloc_pct": bond_alloc_pct,
        "coverage_pct": coverage,
        "version": current["version"],
        "version_source": current["version_source"],
        "version_state": current["version_state"],
        "available_at": current["available_at"],
        "content_hash": cur_hash,
        "content_hash_match": hash_match,
        "identity_state": (IDENTITY_STATE_RESOLVED if not ident["unknown_pct"]
                           else IDENTITY_STATE_BOUNDED),
        "identity_unknown_pct": ident["unknown_pct"],
        "identity_unknown_count": ident["unknown_count"],
        "identity_items": ident["items"],
        "top1_pct": round(pcts[0], 2) if pcts else None,
        "top10_pct": round(sum(pcts[:10]), 2) if pcts else None,
        "classes": classes,
        "certified_absence": bool(latest_complete),
        "latest_period": periods[0]["report_period"],
        "latest_scope": periods[0]["scope"],
        "suspect_periods": [{"report_period": p["report_period"], "sum_pct": p["sum_pct"]}
                            for p in suspect],
        "periods": [{"report_period": p["report_period"], "scope": p.get("scope"),
                     "scope_class": p.get("scope_class"),
                     "n_holdings": p["n_holdings"],
                     "sum_pct": None if p["sum_pct"] is None else round(p["sum_pct"], 2),
                     "version": p["version"], "available_at": p["available_at"],
                     "version_state": p["version_state"],
                     "age_days": p["age_days"]} for p in periods[:lookback]],
    }


# ── 资格 ─────────────────────────────────────────────────────
def bond_alloc_pct(conn, fcode: str, as_of: str):
    """债券占净比（与 risk_gate._alloc 同口径；单独实现避免循环导入）。"""
    if not _has_table(conn, "src_pzd_profile"):
        return None
    row = conn.execute(
        "SELECT asset_alloc_json FROM src_pzd_profile WHERE code=? AND business_date<=?"
        " ORDER BY business_date DESC LIMIT 1", (fcode, as_of)).fetchone()
    raw = row[0] if row else None
    if not raw:
        row = conn.execute(
            "SELECT asset_alloc_json FROM src_pzd_profile WHERE code=? AND business_date>?"
            " ORDER BY business_date ASC LIMIT 1", (fcode, as_of)).fetchone()
        raw = row[0] if row else None
        if raw:
            try:
                cats = json.loads(raw).get("categories") or []
            except (TypeError, ValueError):
                cats = []
            last = str(cats[-1])[:10] if cats else ""
            if not last or last > str(as_of)[:10]:
                raw = None
    if not raw:
        return None
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return None
    for item in (data.get("series") or []):
        if item.get("name") != "债券占净比":
            continue
        vals = item.get("data") or []
        if not vals:
            return None
        try:
            return float(vals[-1])
        except (TypeError, ValueError):
            return None
    return None


bond_alloc_pct_of = bond_alloc_pct


def _worst_case_identity(ev: dict, limits: dict) -> list:
    """未知身份是否可能翻转某个硬门结论（最坏情况上界）。"""
    unknown = float(ev.get("identity_unknown_pct") or 0.0)
    if unknown <= 0:
        return []
    classes = ev.get("classes") or {}
    conv = float((classes.get("convertible") or {}).get("pct") or 0.0)
    credit = float((classes.get("credit") or {}).get("pct") or 0.0)
    out = []
    if conv <= limits["convertible_block"] and conv + unknown > limits["convertible_block"]:
        out.append("convertible")
    if credit <= limits["credit_issuer_block"] and credit + unknown > limits["credit_issuer_block"]:
        out.append("credit_issuer")
    if credit <= limits["credit_top3_block"] and credit + unknown > limits["credit_top3_block"]:
        out.append("credit_top3")
    return out


def eligibility(conn, fcode: str, as_of: str, *, kind=None, bond_alloc_pct=None,
                limits=None, max_age_days: int = DEFAULT_MAX_AGE_DAYS,
                lookback: int = DEFAULT_LOOKBACK) -> dict:
    """把持仓证据压成资格结论：qualified / insufficient（不进榜）。

    证据不足（披露深度不够、版本对不上、身份可能翻转硬门）一律 insufficient，
    不再默认「没有风险信号 = 通过」。
    """
    limits = dict(DEFAULT_LIMITS, **(limits or {}))
    alloc = bond_alloc_pct if bond_alloc_pct is not None else bond_alloc_pct_of(conn, fcode, as_of)
    ev = evidence(conn, fcode, as_of, kind=kind, bond_alloc_pct=alloc,
                  max_age_days=max_age_days, lookback=lookback)
    reasons = []
    if not ev.get("available"):
        reasons.append(str(ev.get("reason") or "no_holdings"))
    else:
        scope = ev.get("scope")
        if scope != SCOPE_FULL:
            reasons.append("scope_%s" % (scope or "unknown"))
        if ev.get("version_state") == "mismatch":
            reasons.append("version_unavailable")
        if ev.get("content_hash_match") is False:
            reasons.append("content_hash_mismatch")
        if _worst_case_identity(ev, limits):
            reasons.append("insufficient_identity")
    identity_state = ev.get("identity_state") or IDENTITY_STATE_INSUFFICIENT
    if "insufficient_identity" in reasons:
        identity_state = IDENTITY_STATE_INSUFFICIENT
    if reasons:
        quality = QUALITY_INSUFFICIENT
    elif (ev.get("coverage_pct") is not None and float(ev["coverage_pct"]) < 95.0) \
            or identity_state == IDENTITY_STATE_BOUNDED:
        quality = QUALITY_LIMITED
    else:
        quality = QUALITY_QUALIFIED
    return {
        "fcode": fcode,
        "as_of": str(as_of)[:10],
        "qualified": not reasons,
        "state": QUALITY_QUALIFIED if not reasons else QUALITY_INSUFFICIENT,
        "reasons": reasons,
        "label": ("持仓证据不足（%s）" % "、".join(reasons)) if reasons else "持仓证据完整",
        # 最小字段（榜单/详情/审计共用）
        "holdings_scope": ev.get("scope"),
        "holdings_coverage_pct": ev.get("coverage_pct"),
        "holdings_identity_state": identity_state,
        "holdings_evidence_quality": quality,
        "report_period": ev.get("report_period"),
        "available_at": ev.get("available_at"),
        "version": ev.get("version"),
        "version_state": ev.get("version_state"),
        "items_count": ev.get("items_count"),
        "sum_pct": ev.get("sum_pct"),
        "unknown_pct": ev.get("identity_unknown_pct"),
        "detail": ev,
    }


# ── 台账写入 ─────────────────────────────────────────────────
def _same_num(a, b) -> bool:
    if a is None and b is None:
        return True
    if a is None or b is None:
        return False
    return abs(float(a) - float(b)) < 1e-6


def _same_hash(conn, fcode: str, report_period: str, content_hash) -> bool:
    row = conn.execute(
        "SELECT content_hash FROM fund_holding_disclosure WHERE fcode=? AND report_period=?",
        (fcode, report_period)).fetchone()
    if not row or not row[0]:
        return True
    return str(row[0]) == str(content_hash)


def record_disclosure(conn, fcode: str, report_period: str, *, scope: str,
                      n_holdings=None, sum_pct=None, bond_alloc_pct=None,
                      observed_at=None, raw_sha256=None, basis=None, now=None,
                      revision_reason=None, items_count=None, coverage_pct=None,
                      available_at=None, content_hash=None, source=None,
                      depth_class=None) -> dict:
    """把某期披露口径写入台账；同一期内容变化时追加版本行，不删历史。

    版本号在同一 (fcode, report_period) 内单调递增；available_at 是该版本可被使用
    的时点（默认取 src 侧观测时间），content_hash 是披露内容指纹。
    """
    now = now or date.today().isoformat() + "T00:00:00+08:00"
    scope_class = _scope_class(scope)
    items = int(items_count if items_count is not None else (n_holdings or 0)) or None
    depth = depth_class or _depth_from_rows(items)
    if coverage_pct is None and bond_alloc_pct and sum_pct is not None and bond_alloc_pct > 0:
        coverage_pct = round(float(sum_pct) / float(bond_alloc_pct) * 100, 4)
    if content_hash is None:
        try:
            content_hash = rows_hash(_period_rows(conn, fcode, report_period))
        except Exception:
            content_hash = None
    if available_at is None:
        available_at = observed_at or _src_observed_at(conn, fcode, report_period) or now
    source = source or "snapshot"

    cur_cols = _cols(conn, "fund_holding_disclosure")
    ver_cols = _cols(conn, "fund_holding_disclosure_version")
    prev = conn.execute(
        "SELECT scope, n_holdings, sum_pct, observed_at, raw_sha256, first_seen_at"
        " FROM fund_holding_disclosure WHERE fcode=? AND report_period=?",
        (fcode, report_period)).fetchone()
    prev_json = None
    if prev is not None:
        prev_json = json.dumps({"scope": prev[0], "n_holdings": prev[1],
                                "sum_pct": prev[2], "observed_at": prev[3],
                                "raw_sha256": prev[4]}, ensure_ascii=False)
    same = (prev is not None
            and _scope_class(prev[0]) == scope_class and prev[1] == items
            and _same_num(prev[2], sum_pct) and prev[4] == raw_sha256
            and ("content_hash" not in cur_cols
                 or _same_hash(conn, fcode, report_period, content_hash)))
    if same:
        return {"written": False, "reason": "unchanged", "revision": None}
    first_seen = prev[5] if prev is not None and prev[5] else now
    if prev is None:
        reason = revision_reason or "first_record"
    else:
        reason = revision_reason or "same_period_rewrite"
    # 版本号取"当前表 version"与"版本链 MAX(version)"的较大者再 +1：0072 回填的
    # legacy 行有 version=1 但没有版本行，只看版本链会把新写入也记成 v1。
    base_version = 0
    if "version" in ver_cols:
        row = conn.execute(
            "SELECT COALESCE(MAX(version), 0) FROM fund_holding_disclosure_version"
            " WHERE fcode=? AND report_period=?", (fcode, report_period)).fetchone()
        base_version = int((row[0] if row else 0) or 0)
    if "version" in cur_cols:
        row = conn.execute(
            "SELECT COALESCE(version, 0) FROM fund_holding_disclosure"
            " WHERE fcode=? AND report_period=?", (fcode, report_period)).fetchone()
        base_version = max(base_version, int((row[0] if row else 0) or 0))
    version = base_version + 1

    cur_vals = {"fcode": fcode, "report_period": report_period, "scope": scope,
                "n_holdings": items, "sum_pct": sum_pct,
                "bond_alloc_pct": bond_alloc_pct, "observed_at": observed_at,
                "first_seen_at": first_seen, "raw_sha256": raw_sha256,
                "basis": basis, "determined_at": now}
    cur_new = {"scope_class": scope_class, "depth_class": depth,
               "items_count": items, "coverage_pct": coverage_pct,
               "available_at": available_at, "content_hash": content_hash,
               "version": version, "source": source, "legacy": 0}
    cur_all = [c for c in cur_vals if c in cur_cols]
    cur_extra = [c for c in cur_new if c in cur_cols]
    conn.execute(
        "INSERT INTO fund_holding_disclosure(%s) VALUES(%s)"
        " ON CONFLICT(fcode, report_period) DO UPDATE SET %s" % (
            ",".join(cur_all + cur_extra),
            ",".join("?" * (len(cur_all) + len(cur_extra))),
            ",".join("%s=excluded.%s" % (c, c) for c in cur_all + cur_extra
                     if c not in ("fcode", "report_period", "first_seen_at"))),
        tuple([cur_vals[c] for c in cur_all] + [cur_new[c] for c in cur_extra]))

    ver_vals = {"fcode": fcode, "report_period": report_period, "scope": scope,
                "n_holdings": items, "sum_pct": sum_pct,
                "bond_alloc_pct": bond_alloc_pct, "observed_at": observed_at,
                "raw_sha256": raw_sha256, "revision_reason": reason,
                "prev_json": prev_json, "recorded_at": now}
    ver_new = {"scope_class": scope_class, "depth_class": depth,
               "items_count": items, "coverage_pct": coverage_pct,
               "available_at": available_at, "content_hash": content_hash,
               "version": version, "source": source}
    ver_all = [c for c in ver_vals if c in ver_cols]
    ver_extra = [c for c in ver_new if c in ver_cols]
    conn.execute(
        "INSERT INTO fund_holding_disclosure_version(%s) VALUES(%s)" % (
            ",".join(ver_all + ver_extra),
            ",".join("?" * (len(ver_all) + len(ver_extra)))),
        tuple([ver_vals[c] for c in ver_all] + [ver_new[c] for c in ver_extra]))
    return {"written": True, "reason": reason, "revision": prev_json is not None,
            "version": version, "available_at": available_at,
            "content_hash": content_hash, "scope_class": scope_class}
