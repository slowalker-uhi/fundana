"""D-118：展示配额与质量判定的解耦（影子实现，不改正式榜）。

问题（Stage 6.18 §9 / D-118）：稳健榜名额与增强榜数量共用一个容量约束
（engine._formal_board_counts：目标上限 320 + 小榜至少占 25%）。增强榜只剩
12 只时稳健榜被压到 36 只，反之亦然。用户看到"稳健榜变短"不是基金变差，
而是另一个榜的容量在牵制它——展示配额与质量判定被绑在一起。

本模块只回答"若每个榜各有独立展示上限，同一份冻结输入会展示谁"：

* 候选必须先通过全部既有质量/风险/持仓门（调用方给的 qualified）；
* 家族/公司/风格上限、排序与 tie-break 一律沿用，影子不放宽任何条件；
* 候选不足时影子就短，blocked_reason="insufficient_qualified"，绝不补造；
* 只读入参、只返回新对象，不改调用方的 candidates / picks。

为什么不在这里重新判定质量：判定逻辑散落在 engine 的 L1–L9、风险门、持仓门
与 _select_concentrated 里，复制一份必然漂移。调用方把"已通过全部门的候选"
与该榜"配额截断之前的合格顺序"（board_rules["eligible_codes"]）传进来，
本模块只做配额算术与差异归因。未给 eligible_codes 时按 dedupe_policy 自己做
家族/公司/风格去重（同一套上限，只收紧不放松）。
"""
from __future__ import annotations

from typing import Any, Iterable

# 展示上限的默认候选值。它只是"最多能展示多少"，不是"必须凑满多少"：
# 通过全部门且去重后不足 cap 时，影子就停在合格数上，并记 insufficient_qualified。
DEFAULT_DISPLAY_CAP = 50

# held_back 的归因类别（D-118 验收口径）。style_cap 单列，避免把"风格/类别
# 上限"误记成"公司上限"。
REASON_CAP = "cap"                  # 展示上限命中（含榜自身的总量配额）
REASON_FAMILY = "family_dedupe"     # 同一基金多份额，家族去重
REASON_COMPANY = "company_cap"      # 单公司上限
REASON_QUALITY = "quality_gate"     # 未通过既有质量/风险/持仓门
REASON_STYLE = "style_cap"          # 风格/类别上限（含增强、转债上限）

REASONS = (REASON_CAP, REASON_FAMILY, REASON_COMPANY, REASON_QUALITY, REASON_STYLE)

# engine 内部落选原因 -> 本模块的归因类别。原始原因保留在 source_reason，
# 报告里既能看出"被展示上限挡住"，也能看出具体是哪一条上限。
_REASON_MAP = {
    "formal_target_trim": REASON_CAP,
    "watch_quota": REASON_CAP,
    "locked_quota": REASON_CAP,
    "enhanced_total_quota": REASON_CAP,
    "family_rep_lost": REASON_FAMILY,
    "family_cap": REASON_FAMILY,
    "company_cap": REASON_COMPANY,
    "core_style_cap": REASON_STYLE,
    "core10_style_cap": REASON_STYLE,
    "core10_convertible_cap": REASON_STYLE,
    "core10_enhanced_cap": REASON_STYLE,
    "enhanced_style_quota": REASON_STYLE,
    "core_style_excluded": REASON_QUALITY,
    "core_share_scale": REASON_QUALITY,
    "core_manager_tenure": REASON_QUALITY,
    "core_not_full_3y": REASON_QUALITY,
    "long_5y_coverage": REASON_QUALITY,
    "long_5y_annual_missing": REASON_QUALITY,
    "long_manager_coverage": REASON_QUALITY,
    "high_corr": REASON_QUALITY,
}


def reason_of(source):
    """把 engine 的落选原因归到五类之一；未知原因按展示上限计。"""
    if not source:
        return REASON_CAP
    return _REASON_MAP.get(str(source), REASON_CAP)


def _num(value):
    try:
        if value is None:
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def _candidate(item):
    """归一化一个候选；不改原对象。"""
    code = str(item.get("fcode") or item.get("code") or "")
    score = item.get("score")
    if score is None:
        score = item.get("rank_score")
    return {
        "fcode": code,
        "score": _num(score),
        "family_id": item.get("family_id") or None,
        "company_name": item.get("company_name") or None,
        "style_code": item.get("style_code") or None,
        "qualified": bool(item.get("qualified", True)),
        "selected": bool(item.get("selected", False)),
        "source_reason": item.get("excluded_reason") or item.get("reason") or None,
    }


def _order_key(c):
    """没有显式顺序时按分数降序、代码升序（与 engine 的 tie-break 一致）。"""
    score = c["score"]
    return (-(score if score is not None else -1e9), c["fcode"])


def _policy(dedupe_policy):
    p = dict(dedupe_policy or {})
    out = {
        "family_cap": p.get("family_cap"),
        "company_cap": p.get("company_cap"),
        "style_caps": dict(p.get("style_caps") or {}),
        "enhanced_cap": p.get("enhanced_cap"),
        "convertible_cap": p.get("convertible_cap"),
    }
    for key in ("family_cap", "company_cap", "enhanced_cap", "convertible_cap"):
        if out[key] is not None:
            out[key] = int(out[key])
    out["style_caps"] = {k: int(v) for k, v in out["style_caps"].items() if v is not None}
    return out


def _dedupe(items, policy):
    """按风格 -> 家族 -> 公司上限去重（顺序与 engine 一致）。只收紧不放松。

    上限为 None 表示该维度不限制。返回 (kept, hits)。
    """
    fam_cap = policy.get("family_cap")
    comp_cap = policy.get("company_cap")
    style_caps = policy.get("style_caps") or {}
    enh_cap = policy.get("enhanced_cap")
    conv_cap = policy.get("convertible_cap")
    fam_seen = {}
    comp_seen = {}
    style_seen = {}
    n_enh = 0
    n_conv = 0
    kept = []
    hits = []
    for c in items:
        style = c.get("style_code") or ""
        cap = style_caps.get(style)
        if cap is not None and style_seen.get(style, 0) >= cap:
            hits.append({"code": c["fcode"], "reason": REASON_STYLE,
                         "source_reason": "style_cap", "style": style})
            continue
        if style == "bond_convertible" and conv_cap is not None and n_conv >= conv_cap:
            hits.append({"code": c["fcode"], "reason": REASON_STYLE,
                         "source_reason": "convertible_cap", "style": style})
            continue
        if style in ("bond_primary_enhanced", "bond_secondary_enhanced") and \
                enh_cap is not None and n_enh >= enh_cap:
            hits.append({"code": c["fcode"], "reason": REASON_STYLE,
                         "source_reason": "enhanced_cap", "style": style})
            continue
        fam = c.get("family_id") or c["fcode"]
        if fam_cap is not None and fam_seen.get(fam, 0) >= fam_cap:
            hits.append({"code": c["fcode"], "reason": REASON_FAMILY,
                         "source_reason": "family_cap", "family_id": fam})
            continue
        comp = c.get("company_name") or ""
        if comp and comp_cap is not None and comp_seen.get(comp, 0) >= comp_cap:
            hits.append({"code": c["fcode"], "reason": REASON_COMPANY,
                         "source_reason": "company_cap", "company": comp})
            continue
        fam_seen[fam] = fam_seen.get(fam, 0) + 1
        if comp:
            comp_seen[comp] = comp_seen.get(comp, 0) + 1
        style_seen[style] = style_seen.get(style, 0) + 1
        if style in ("bond_primary_enhanced", "bond_secondary_enhanced"):
            n_enh += 1
        if style == "bond_convertible":
            n_conv += 1
        kept.append(c)
    return kept, hits


def compute_board_quota(board, candidates, cap, dedupe_policy=None, board_rules=None):
    """算一个榜的影子配额。

    入参
    ----
    board : 榜名
    candidates : 候选列表；每项至少 fcode，可选 score/rank_score、family_id、
        company_name、style_code、qualified、selected、excluded_reason。
        qualified=False 表示未通过既有质量门——只会记成 held_back 的
        quality_gate，永远不进影子。
    cap : 该榜展示上限（只是上限，不足不补）
    dedupe_policy : 家族/公司/风格上限口径（由 board_catalog 给出）
    board_rules : 可选 eligible_codes（配额截断之前的合格顺序）、
        formal_selected（正式榜成员，缺省取 candidates 里 selected=True 者）

    返回 {board, cap, selected, shadow_selected, held_back, blocked_reason, detail}：
    selected 是正式榜规模，shadow_selected 是影子规模；held_back 逐只记 code
    与原因；detail 带完整对照与告警。
    """
    cap = max(0, int(cap))
    rules = dict(board_rules or {})
    policy = _policy(dedupe_policy)
    items = [_candidate(c) for c in (candidates or [])]
    warnings = []

    by_code = {c["fcode"]: c for c in items}
    qualified = [c for c in items if c["qualified"]]
    not_qualified = [c for c in items if not c["qualified"]]

    eligible_codes = rules.get("eligible_codes")
    if eligible_codes is not None:
        # 正式路径已经做完家族/公司/风格去重，这里只按它给的顺序取合格者，
        # 不再重复去重（二次去重会把"已通过"的候选再次计成落选）。
        order = {str(code): idx for idx, code in enumerate(eligible_codes)}
        eligible = sorted((c for c in qualified if c["fcode"] in order),
                          key=lambda c: order[c["fcode"]])
        dedupe_hits = []
        dedupe_applied = "upstream"
    else:
        eligible, dedupe_hits = _dedupe(sorted(qualified, key=_order_key), policy)
        dedupe_applied = "local"

    eligible_set = set(c["fcode"] for c in eligible)
    eligible_rank = {c["fcode"]: idx + 1 for idx, c in enumerate(eligible)}
    shadow = eligible[:cap]
    shadow_codes = [c["fcode"] for c in shadow]
    shadow_set = set(shadow_codes)

    formal = rules.get("formal_selected")
    if formal is None:
        formal_codes = [c["fcode"] for c in items if c["selected"]]
    else:
        formal_codes = [str(code) for code in formal]
    formal_set = set(formal_codes)
    missing_formal = [code for code in formal_codes if code not in by_code]

    # 影子只能扩容、不能挤掉正式成员：出现 lost 就是口径 bug，写进 warnings。
    lost = [code for code in formal_codes if code not in shadow_set]
    if lost:
        warnings.append("shadow_lost_formal_member")

    hit_reason = {h["code"]: h for h in dedupe_hits}
    held = []
    for c in items:
        code = c["fcode"]
        if code in shadow_set:
            continue
        if not c["qualified"]:
            held.append({"code": code, "reason": REASON_QUALITY,
                         "source_reason": c["source_reason"] or "not_qualified"})
            continue
        if code in hit_reason:
            entry = {"code": code, "reason": hit_reason[code]["reason"]}
            entry.update({k: v for k, v in hit_reason[code].items() if k != "code"})
            held.append(entry)
            continue
        if code in eligible_set:
            # 合格但排在 cap 之后：展示上限命中。
            held.append({"code": code, "reason": REASON_CAP,
                         "source_reason": "display_cap",
                         "rank": eligible_rank[code]})
            continue
        source = c["source_reason"]
        held.append({"code": code, "reason": reason_of(source),
                     "source_reason": source or "not_in_eligible"})

    counts = dict((r, 0) for r in REASONS)
    for h in held:
        counts[h["reason"]] = counts.get(h["reason"], 0) + 1

    binding_limits = [str(x) for x in (rules.get("binding_limits") or [])]
    shortfall = cap - len(shadow_codes)
    if cap == 0:
        blocked_reason = None
        note = "cap_zero"
    elif shortfall > 0:
        # 合格候选（在"不放宽任何条件"的口径下）不够填满上限。这是诚实结论，
        # 不是错误：宁短不补。binding_limits 说明缺口是被哪条规则挡住的。
        blocked_reason = "insufficient_qualified"
        note = "eligible_below_cap"
    else:
        blocked_reason = None
        note = "cap_filled"
    if shortfall > 0 and binding_limits:
        note = "eligible_below_cap_limits_binding"
        warnings.append("cap_unfilled_by_other_limits")

    detail = {
        "board": board,
        "cap": cap,
        "dedupe_policy": policy,
        "dedupe_applied": dedupe_applied,
        "qualified_total": len(qualified),
        "not_qualified_total": len(not_qualified),
        "eligible_total": len(eligible),
        "eligible_codes": [c["fcode"] for c in eligible],
        "selected_codes": formal_codes,
        "shadow_codes": shadow_codes,
        "gained": [c for c in shadow_codes if c not in formal_set],
        "lost": lost,
        "held_back": held,
        "held_back_count": len(held),
        "held_back_by_reason": counts,
        "cap_shortfall": shortfall,
        "cap_note": note,
        # window：eligible 的重建窗口。truncation_tail=榜尾截断可还原（完整）；
        # picks_only=只看得见正式成员（风格/相关性等选样规则绑定，未展开）；
        # all_passed=调用方给了全量合格集。
        "window": rules.get("window") or "truncation_tail",
        "binding_limits": binding_limits,
        "formal_missing_from_pool": missing_formal,
        "warnings": warnings,
    }
    return {
        "board": board,
        "cap": cap,
        "selected": len(formal_codes),
        "shadow_selected": len(shadow_codes),
        "held_back": held,
        "blocked_reason": blocked_reason,
        "detail": detail,
    }


def summarize(rows):
    """把多个榜的影子结果压成一张对照表（审计 JSON 用）。"""
    out = {}
    for row in rows or []:
        d = row.get("detail") or {}
        out[row["board"]] = {
            "cap": row["cap"],
            "selected": row["selected"],
            "shadow_selected": row["shadow_selected"],
            "delta": row["shadow_selected"] - row["selected"],
            "held_back": len(row.get("held_back") or []),
            "blocked_reason": row.get("blocked_reason"),
            "held_back_by_reason": d.get("held_back_by_reason"),
        }
    return out
