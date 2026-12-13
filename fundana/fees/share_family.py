"""实体-份额关系（F-123 / F-124，D-121）。

问题
----
同一只基金常有 A/C/E/I 多个份额：持仓完全相同，费率、销售服务费、申购门槛不同。
如果按"基金代码"排名，同族多份额会重复占榜（生产 2026-12-12 的 268 条 pick 里有
13 组同族重复，最重的族一次占 6 个坑）；如果按"基金公司 + 名称"关联，生产现有
规则又会把「富国稳健增强债券A/B」剥成 family "…债券A/"（只剥了 B）、
把「(后端)」另立一族、还会从「…18个月」里抠出数字当份额字母。

本模块只做"关系推断"：从代码/名称/公司/成立日/规模推断 family_key 与 share_class，
并把推断的置信度和 unknown 一起给出。它不写库、不改筛选、不删任何候选；
是否合并占榜由上层决定。

置信度约定
----------
- confirmed：调用方给出的登记事实（例如生产 fund_share_class 原始值）
- derived  ：名称里显式写出的份额字母（A/C、A/B）剥离后得到
- inferred ：仅靠"公司+基础名"相等推断同族，名称未写份额字母
- unknown  ：公司缺失、基础名为空、或名称无法解析（例如法定全名）

unknown 不等于"不同族"，也不等于"同族"：它表示没有证据，必须留给人工/后续数据。
"""
from __future__ import annotations

import json
import re
import sqlite3

from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

CONFIDENCE_ORDER: tuple[str, ...] = ("confirmed", "derived", "inferred", "unknown")

LEGAL_TAIL = "证券投资基金"
BACKEND_MARKERS: tuple[str, ...] = ("(后端收费)", "(后端)", "（后端收费）", "（后端）")
# 这些缩写以大写字母结尾，不能把末位字母当份额类别
ACRONYM_SUFFIXES: tuple[str, ...] = ("LOF", "ETF", "QDII", "FOF", "REITs")
TYPE_SUFFIXES: tuple[str, ...] = ("债券型", "股票型", "混合型", "货币型", "指数型")

_PAIR_RE = re.compile(r"^(?P<base>.+?)(?P<cls>[A-Z])/(?P<cls2>[A-Z])$")
_SINGLE_RE = re.compile(r"^(?P<base>.+?)(?P<cls>[A-Z])(?:类)?(?:份额)?$")
_WS_RE = re.compile(r"[\s\u3000]+")


def min_confidence(*levels: str) -> str:
    worst = "confirmed"
    for level in levels:
        if level not in CONFIDENCE_ORDER:
            return "unknown"
        if CONFIDENCE_ORDER.index(level) > CONFIDENCE_ORDER.index(worst):
            worst = level
    return worst


def _normalize_parens(text: str) -> str:
    return text.replace("（", "(").replace("）", ")").strip()


@dataclass(frozen=True)
class ShareIdentity:
    base_name: str
    share_class: str | None
    backend: bool
    confidence: str
    reasons: tuple[str, ...] = ()

    def to_json(self) -> dict[str, Any]:
        return {"base_name": self.base_name, "share_class": self.share_class,
                "backend": self.backend, "confidence": self.confidence,
                "reasons": list(self.reasons)}


def _strip_backend(name: str) -> tuple[str, bool]:
    for marker in BACKEND_MARKERS:
        if name.endswith(marker):
            return name[: -len(marker)].rstrip(), True
    return name, False


def split_share_class(name: str) -> ShareIdentity:
    """从基金名称拆出基础名与份额类别。

    只认 A-Z 单字母或 A/B 这类显式后缀：
    - 「…证券投资基金」是法定全名，剥掉后若没有字母 → share_class=None（unknown 语义）；
    - 数字（"18个月"、"两年期"）永不当作份额类别；
    - 「(后端)」单独标记，基础名与前端份额一致（同一组合，仅收费方式不同）。
    """
    raw = _normalize_parens(str(name or ""))
    if not raw:
        return ShareIdentity("", None, False, "unknown", ("empty_name",))
    reasons: list[str] = []
    body, backend = _strip_backend(raw)
    if backend:
        reasons.append("backend_mode")

    if body.endswith(LEGAL_TAIL):
        body = body[: -len(LEGAL_TAIL)].rstrip()
        reasons.append("legal_name_tail")

    acronym = next((s for s in ACRONYM_SUFFIXES if body.upper().endswith(s)), None)
    if acronym:
        body_no_acr = body[: -len(acronym)].rstrip()
        if body_no_acr.endswith(")") or body_no_acr.endswith("-"):
            body_no_acr = body_no_acr.rstrip(")-")
        reasons.append("acronym_suffix")
        return ShareIdentity(body_no_acr, None, backend, "inferred", tuple(reasons))

    match = _PAIR_RE.match(body)
    if match:
        reasons.append("class_pair")
        return ShareIdentity(match.group("base").strip(),
                             "%s/%s" % (match.group("cls"), match.group("cls2")),
                             backend, "derived", tuple(reasons))
    match = _SINGLE_RE.match(body)
    if match and match.group("base").strip():
        reasons.append("class_letter")
        return ShareIdentity(match.group("base").strip(), match.group("cls"),
                             backend, "derived", tuple(reasons))
    if body != raw:
        reasons.append("no_class_letter")
    return ShareIdentity(body, None, backend, "unknown", tuple(reasons or ("no_class_letter",)))


def normalize_base(base_name: str) -> str:
    """基础名归一：去法定尾巴、去类型"型"、去空白。不做同义改写（"发起式"≠"发起"）。"""
    text = _normalize_parens(str(base_name or ""))
    if text.endswith(LEGAL_TAIL):
        text = text[: -len(LEGAL_TAIL)].rstrip()
    for suffix in TYPE_SUFFIXES:
        if text.endswith(suffix):
            text = text[: -len(suffix)]
            break
    return _WS_RE.sub("", text)


@dataclass
class FamilyInference:
    fcode: str
    family_key: str
    base_name: str
    share_class: str | None
    confidence: str
    backend: bool = False
    evidence: dict[str, Any] = field(default_factory=dict)
    unknown_reason: str | None = None

    def to_json(self) -> dict[str, Any]:
        return {"fcode": self.fcode, "family_key": self.family_key,
                "base_name": self.base_name, "share_class": self.share_class,
                "confidence": self.confidence, "backend": self.backend,
                "unknown_reason": self.unknown_reason, "evidence": self.evidence}


def infer_family(fcode: str, name: str, company: str | None = None, *,
                 estab_date: str | None = None,
                 scale_billion: float | None = None,
                 registry_family: str | None = None,
                 registry_class: str | None = None) -> FamilyInference:
    """推断一只基金的族键与份额类别；不把推断当事实输出。"""
    identity = split_share_class(name)
    base = normalize_base(identity.base_name or name)
    notes: list[str] = []
    unknown_reason: str | None = None

    if not base:
        unknown_reason = "empty_base_name"
    if not company:
        unknown_reason = unknown_reason or "company_missing"

    if unknown_reason:
        key = "unknown::%s" % (base or fcode)
        confidence = "unknown"
    else:
        key = "%s::%s" % (company, base)
        confidence = identity.confidence
        if identity.share_class is None and confidence != "unknown":
            confidence = "inferred"
            notes.append("no_explicit_class_letter")

    if registry_family:
        if registry_family != key:
            notes.append("registry_family_differs")
        if registry_family == fcode:
            notes.append("registry_singleton")
    if registry_class and identity.share_class and registry_class != identity.share_class:
        notes.append("registry_class_differs")

    evidence = {
        "rule": "company::normalized_base" if not unknown_reason else "unresolved",
        "raw_name": str(name or ""),
        "base_name": base,
        "share_class": identity.share_class,
        "backend": identity.backend,
        "estab_date": estab_date,
        "scale_billion": scale_billion,
        "registry": {"family_id": registry_family, "class_letter": registry_class},
        "split_reasons": list(identity.reasons),
        "notes": notes,
    }
    return FamilyInference(fcode=fcode, family_key=key, base_name=base,
                           share_class=identity.share_class,
                           confidence=min_confidence(confidence),
                           backend=identity.backend, evidence=evidence,
                           unknown_reason=unknown_reason)


@dataclass
class FamilyGroup:
    family_key: str
    members: list[FamilyInference] = field(default_factory=list)
    confidence: str = "unknown"
    notes: list[str] = field(default_factory=list)

    @property
    def classes(self) -> list[str]:
        return sorted({m.share_class for m in self.members if m.share_class})

    def as_dict(self) -> dict[str, Any]:
        return {"family_key": self.family_key,
                "members": [m.to_json() for m in self.members],
                "classes": self.classes,
                "confidence": self.confidence,
                "notes": list(self.notes)}


def build_families(records: Iterable[FamilyInference]) -> dict[str, FamilyGroup]:
    """按 family_key 聚合。重复份额字母只告警，不删成员。"""
    groups: dict[str, FamilyGroup] = {}
    for rec in records:
        group = groups.setdefault(rec.family_key, FamilyGroup(family_key=rec.family_key))
        group.members.append(rec)
        if rec.confidence == "unknown":
            group.notes.append("member_unknown:%s" % rec.fcode)
    for key, group in groups.items():
        levels = [m.confidence for m in group.members]
        group.confidence = min_confidence(*levels)
        seen: dict[str, str] = {}
        for member in group.members:
            letter = member.share_class
            if not letter:
                continue
            prev = seen.get(letter)
            if prev and prev != member.fcode:
                group.notes.append("duplicate_class_letter:%s:%s/%s"
                                   % (letter, prev, member.fcode))
            seen.setdefault(letter, member.fcode)
        if len(group.members) == 1:
            group.notes.append("singleton_family")
    return groups


# ---------------------------------------------------------------------------
# 只读对比：生产登记值 vs 名称推断
# ---------------------------------------------------------------------------


def _load_rows(conn: sqlite3.Connection, fcodes: Sequence[str] | None = None) -> list[sqlite3.Row]:
    sql = ("SELECT f.fcode, f.name, f.company_name, f.estab_date,"
           " s.family_id, s.class_letter, p.asset_scale_billion"
           " FROM fund f"
           " LEFT JOIN fund_share_class s ON s.fcode = f.fcode"
           " LEFT JOIN fund_profile p ON p.fcode = f.fcode"
           " WHERE f.identity_status IS NULL OR f.identity_status != 'quarantined'")
    params: list[Any] = []
    if fcodes:
        sql += " AND f.fcode IN (%s)" % ",".join("?" for _ in fcodes)
        params.extend(fcodes)
    try:
        return list(conn.execute(sql, params))
    except sqlite3.OperationalError:
        return []


def _inference_for_row(row: sqlite3.Row) -> FamilyInference:
    keys = row.keys()
    return infer_family(
        str(row["fcode"]), str(row["name"] or ""),
        company=str(row["company_name"]) if row["company_name"] else None,
        estab_date=str(row["estab_date"]) if "estab_date" in keys and row["estab_date"] else None,
        scale_billion=float(row["asset_scale_billion"])
        if "asset_scale_billion" in keys and row["asset_scale_billion"] is not None else None,
        registry_family=str(row["family_id"]) if "family_id" in keys and row["family_id"] else None,
        registry_class=str(row["class_letter"]) if "class_letter" in keys and row["class_letter"] else None,
    )


def audit_share_class(conn: sqlite3.Connection) -> dict[str, Any]:
    """生产份额登记体检：数字字母、法定全名、单成员族、族内重复字母。"""
    rows = _load_rows(conn)
    total = len(rows)
    if not total:
        return {"total": 0, "notes": ["fund_or_share_class_unavailable"]}

    numeric: list[dict[str, Any]] = []
    null_letter = 0
    histogram: dict[str, int] = {}
    singleton = 0
    families: dict[str, list[sqlite3.Row]] = {}
    registry_vs_inferred: list[dict[str, Any]] = []

    for row in rows:
        letter = row["class_letter"]
        if letter is None:
            null_letter += 1
        else:
            histogram[str(letter)] = histogram.get(str(letter), 0) + 1
            if str(letter).isdigit():
                numeric.append({"fcode": row["fcode"], "name": row["name"],
                                "class_letter": letter, "family_id": row["family_id"]})
        if row["family_id"] and row["family_id"] == row["fcode"]:
            singleton += 1
        if row["family_id"]:
            families.setdefault(str(row["family_id"]), []).append(row)
        inferred = _inference_for_row(row)
        if letter and inferred.share_class and str(letter) != inferred.share_class:
            registry_vs_inferred.append({"fcode": row["fcode"], "name": row["name"],
                                         "registry": str(letter),
                                         "inferred": inferred.share_class})

    duplicate_letters: list[dict[str, Any]] = []
    for family_id, members in families.items():
        seen: dict[str, str] = {}
        for row in members:
            letter = row["class_letter"]
            if letter is None:
                continue
            prev = seen.get(str(letter))
            if prev and prev != row["fcode"]:
                duplicate_letters.append({"family_id": family_id, "class_letter": str(letter),
                                          "fcodes": [prev, str(row["fcode"])]})
            seen.setdefault(str(letter), str(row["fcode"]))

    return {
        "total": total,
        "null_letter": null_letter,
        "numeric_letter": len(numeric),
        "numeric_letter_samples": numeric[:10],
        "class_histogram": dict(sorted(histogram.items(), key=lambda kv: -kv[1])),
        "singleton_families": singleton,
        "multi_member_families": sum(1 for m in families.values() if len(m) > 1),
        "families_with_duplicate_letter": len(duplicate_letters),
        "duplicate_letter_samples": duplicate_letters[:10],
        "registry_vs_inferred_mismatch": len(registry_vs_inferred),
        "registry_vs_inferred_samples": registry_vs_inferred[:10],
    }


def compare_with_registry(conn: sqlite3.Connection, *, limit: int = 10) -> dict[str, Any]:
    """名称推断与生产 family_id 的分区差异（只看分区，不比字符串格式）。"""
    rows = _load_rows(conn)
    if not rows:
        return {"total": 0, "notes": ["fund_or_share_class_unavailable"]}
    by_code: dict[str, sqlite3.Row] = {str(r["fcode"]): r for r in rows}
    inferred: dict[str, FamilyInference] = {code: _inference_for_row(r) for code, r in by_code.items()}
    reg_families: dict[str, set[str]] = {}
    for row in rows:
        if row["family_id"]:
            reg_families.setdefault(str(row["family_id"]), set()).add(str(row["fcode"]))

    split_families: list[dict[str, Any]] = []
    for family_id, members in reg_families.items():
        if len(members) < 2:
            continue
        keys = {inferred[m].family_key for m in members if m in inferred}
        if len(keys) > 1:
            split_families.append({"family_id": family_id, "members": sorted(members),
                                   "inferred_keys": sorted(keys)})

    inferred_groups: dict[str, set[str]] = {}
    for fcode, inf in inferred.items():
        if inf.unknown_reason:
            continue
        inferred_groups.setdefault(inf.family_key, set()).add(fcode)
    merged_groups: list[dict[str, Any]] = []
    for key, members in inferred_groups.items():
        if len(members) < 2:
            continue
        regids = {str(by_code[m]["family_id"] or m) for m in members if m in by_code}
        if len(regids) > 1:
            merged_groups.append({"inferred_key": key, "members": sorted(members),
                                  "registry_families": sorted(regids)})

    singleton_with_sibling: list[dict[str, Any]] = []
    for fcode, inf in inferred.items():
        if inf.unknown_reason or inf.family_key not in inferred_groups:
            continue
        row = by_code.get(fcode)
        if row is None:
            continue
        family_id = str(row["family_id"] or "")
        if family_id == fcode and len(inferred_groups[inf.family_key]) > 1:
            singleton_with_sibling.append({"fcode": fcode, "name": row["name"],
                                           "family_id": family_id,
                                           "inferred_key": inf.family_key,
                                           "shares_with": sorted(inferred_groups[inf.family_key] - {fcode})})

    unknown = sum(1 for inf in inferred.values() if inf.confidence == "unknown")
    return {
        "total": len(rows),
        "unknown_confidence": unknown,
        "registry_multi_member_families": sum(1 for m in reg_families.values() if len(m) > 1),
        "split_by_inference": len(split_families),
        "split_samples": split_families[:limit],
        "merged_by_inference": len(merged_groups),
        "merged_samples": merged_groups[:limit],
        "singleton_registry_with_inferred_sibling": len(singleton_with_sibling),
        "singleton_samples": singleton_with_sibling[:limit],
    }


def duplicate_board_instances(conn: sqlite3.Connection, run_id: str | None = None,
                              board: str | None = None, *,
                              min_members: int = 2) -> list[dict[str, Any]]:
    """同一板同一族的多个份额同时占榜的实例（只读）。"""
    sql = ("SELECT p.run_id, p.board, p.rank, p.fcode, s.family_id, s.class_letter, f.name"
           " FROM screen_pick p"
           " LEFT JOIN fund_share_class s ON s.fcode = p.fcode"
           " LEFT JOIN fund f ON f.fcode = p.fcode")
    where = []
    params: list[Any] = []
    if run_id:
        where.append("p.run_id = ?")
        params.append(run_id)
    else:
        where.append("p.run_id = (SELECT MAX(run_id) FROM screen_pick)")
    if board:
        where.append("p.board = ?")
        params.append(board)
    sql += " WHERE " + " AND ".join(where)
    try:
        rows = list(conn.execute(sql, params))
    except sqlite3.OperationalError:
        return []

    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for row in rows:
        family = str(row["family_id"] or ("~" + str(row["fcode"])))
        key = (str(row["run_id"]), str(row["board"]), family)
        grouped.setdefault(key, []).append({
            "fcode": str(row["fcode"]),
            "rank": int(row["rank"]) if row["rank"] is not None else None,
            "class_letter": row["class_letter"],
            "name": row["name"],
        })

    out: list[dict[str, Any]] = []
    for (rid, brd, family), members in grouped.items():
        if len({m["fcode"] for m in members}) < min_members:
            continue
        members.sort(key=lambda m: (m["rank"] is None, m["rank"] or 0))
        out.append({"run_id": rid, "board": brd, "family_key": family,
                    "members": members, "count": len(members),
                    "worst_rank": max((m["rank"] or 0) for m in members),
                    "confidence": "derived" if not family.startswith("~") else "unknown"})
    out.sort(key=lambda item: (-item["count"], item["worst_rank"]))
    return out
