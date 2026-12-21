"""榜单元数据（F-49）：把每个榜的业务目标、风险定位、持有期与排序键写清楚。

为什么需要：生产 gen96 的八个榜里，stable 与 core 的成员重合 31/56
（Jaccard 0.492），两者又都用 rank_score 排序——用户看到两个榜却说不清
"为什么这只在 core 不在 stable"。这不是靠调权重能解决的，先把每个榜
承诺什么、用什么池、按什么排、父子关系是什么写成可读契约，再谈优化。

本模块只读、纯声明，不参与排序，也不改任何榜单成员。
"""
from __future__ import annotations

from typing import Any

from .screen import thresholds as T

# objective: 这个榜回答什么问题
# horizon:   建议持有期（天），None 表示不构成持有建议
# pool:      成员来自哪一层
# sort:      实际排序键（与 screen/engine._rank 保持一致）
# parent:    语义上的父榜（子榜是父榜的子集时填写）
BOARDS: list[dict[str, Any]] = [
    {
        "board": T.BOARD_STABLE,
        "label": "稳健榜",
        "objective": "在同类中筛出风险调整后收益稳定、回撤可控、可长期持有的债基",
        "risk_position": "中低风险，纯债/一级债为主",
        "horizon_days": 365,
        "pool": "L1–L9 正式候选（buyable）",
        "sort": "rank_score",
        "parent": None,
        "evidence_level": "LEVEL_1_RESEARCH",
        "note": "与 core 共用 rank_score，差别只在 company_cap / 家族折叠，"
                "重合度高属设计结果而非缺陷",
    },
    {
        "board": T.BOARD_ENHANCED,
        "label": "增强榜",
        "objective": "在可控额外风险下获取高于纯债的收益（二级债/可转债敞口）",
        "risk_position": "中风险，含权益或转债敞口",
        "horizon_days": 365,
        "pool": "enhanced_admission 通过者（严格准入）",
        "sort": "formal_score",
        "parent": None,
        "evidence_level": "LEVEL_1_RESEARCH",
        "note": "生产 gen96 为空是数据/准入口径结果，不是链路失败",
    },
    {
        "board": T.BOARD_CORE,
        "label": "核心榜",
        "objective": "跨风格筛选视角：按规则给出核心持仓候选（不是必须凑满 50 只的推荐名单）",
        "risk_position": "中低风险，跨风格分散",
        "horizon_days": 365,
        "pool": "正式候选跨风格精选（target_max）",
        "sort": "rank_score",
        "parent": T.BOARD_STABLE,
        "evidence_level": "LEVEL_1_RESEARCH",
        "note": "核心榜是筛选视角：合格候选不足时榜单变短，不放宽门槛；"
                "core ⊄ stable（stable 另有 company_cap 与家族折叠）",
    },
    {
        "board": T.BOARD_CORE10,
        "label": "核心10",
        "objective": "组合工具：在 core 内做独立家族与相关性去重，只有满足分散条件时才称组合",
        "risk_position": "中低风险，低相关组合",
        "horizon_days": 365,
        "pool": "core 成员（日收益序列完整者）",
        "sort": "rank_score（含相关性剔除）",
        "parent": T.BOARD_CORE,
        "evidence_level": "LEVEL_1_RESEARCH",
        "note": "组合层分散化与单基金质量是两个目标；不足 2 只独立家族或无法证明"
                "充分同窗相关时显示“暂无满足约束的分散组合”，不把 1 只基金称为分散榜",
    },
    {
        "board": T.BOARD_LONG,
        "label": "长期榜",
        "objective": "长期筛选视角：3 年完整 + 5 年覆盖达标的长期持有候选",
        "risk_position": "中低风险，长周期",
        "horizon_days": 1095,
        "pool": "3y 完整、5y 覆盖 >= 阈值者",
        "sort": "long_score",
        "parent": None,
        "evidence_level": "LEVEL_1_RESEARCH",
        "note": "长期证据不足时只展示合格候选，不凑名额；5 年覆盖/年化缺一不可",
    },
    {
        "board": T.BOARD_WATCH,
        "label": "观察榜",
        "objective": "实际状态视图：质量合格但当期买不到（限购/暂停申购/封闭）",
        "risk_position": "同稳健榜",
        "horizon_days": None,
        "pool": "L2 质量合格者",
        "sort": "formal_score",
        "parent": None,
        "evidence_level": "LEVEL_1_RESEARCH",
        "note": "不是推荐榜，用于解释'为什么它没进正式榜'；已证持仓超限单独标红，"
                "不能当作可投候选",
    },
    {
        "board": T.BOARD_LOCKED,
        "label": "受限榜",
        "objective": "实际状态视图：质量合格但持有期受限（定开/持有期债基）",
        "risk_position": "同稳健榜",
        "horizon_days": None,
        "pool": "L3 质量合格者",
        "sort": "formal_score",
        "parent": None,
        "evidence_level": "LEVEL_1_RESEARCH",
        "note": "持有期来自 fees/model.py holding_days；按实际状态看，不混入正式可投榜",
    },
    {
        "board": T.BOARD_ROOKIE,
        "label": "新锐榜",
        "objective": "短历史视角：历史 1–3 年、缺 3 年窗口但短中期表现稳定的新基金",
        "risk_position": "中低风险，样本较短",
        "horizon_days": 180,
        "pool": "成立 1–3 年且通过短中期门槛者",
        "sort": "rank_score",
        "parent": None,
        "evidence_level": "LEVEL_1_RESEARCH",
        "note": "短样本不确定性高；无冻结持仓风险结论时明确标注，不能读成已通过持仓硬门",
    },
]
# ── D-118：展示配额口径 ────────────────────────────────────────────
# 问题：正式榜的名额与"小榜至少占 25%"共用一个容量约束，于是稳健榜规模被
# 增强榜的数量牵着走（gen102：enhanced 只有 12 只 → stable 被压到 36 只）。
# 这里把每个榜"最多展示多少、按什么口径去重"单独写清，与质量判定解耦：
# cap 是**上限**不是目标数，合格候选不足时宁可榜单变短，也不放宽任何门。
#
# 取值依据：
#   stable / enhanced  = DEFAULT_DISPLAY_CAP(50)：D-118 要解耦的就是这两个榜，
#                        给同一个上限才谈得上"各自独立"，也避免又一次互相牵制；
#   其余榜沿用 thresholds 里已有的配额常量，不改口径，避免影子实现顺带改业务。
DISPLAY_CAPS: dict[str, int] = {
    T.BOARD_STABLE: 50,
    T.BOARD_ENHANCED: 50,
    T.BOARD_CORE: T.CORE_QUOTA,
    T.BOARD_CORE10: T.CORE10_QUOTA,
    T.BOARD_LONG: T.LONG_QUOTA,
    T.BOARD_WATCH: T.WATCH_QUOTA,
    T.BOARD_LOCKED: T.LOCKED_QUOTA,
    T.BOARD_ROOKIE: T.ROOKIE_QUOTA,
}

# dedupe：该榜在"配额截断之前"要执行的去重口径。键含义与 screen/quota.py 一致：
#   family_cap / company_cap  同一基金多份额、同一公司的最多只数
#   style_caps                按 style_code 的风格上限（None 表示不限制）
#   enhanced_cap              增强/二级债类上限（0 表示该榜不收，None 不限制）
#   convertible_cap           可转债上限（同上）
#   quota_per_style/quota_total  增强榜的每风格与总量配额（选样规则，不是质量门）
NO_DEDUPE: dict[str, Any] = {}

DEDUPE_POLICIES: dict[str, dict[str, Any]] = {
    # 稳健/增强：只做家族折叠 + 公司上限，与 engine._rank 对正式榜的处理一致
    T.BOARD_STABLE: {"family_cap": T.FAMILY_CAP, "company_cap": T.COMPANY_CAP},
    T.BOARD_ENHANCED: {
        "family_cap": T.FAMILY_CAP,
        "company_cap": T.COMPANY_CAP,
        # 风格/总量配额属"选样规则"（ENHANCED_RELATIVE），不是质量判定；
        # 影子把它记为 held_back 的 style_cap / cap，不放宽也不重算。
        "quota_per_style": T.ENHANCED_RELATIVE.get("quota_per_style"),
        "quota_total": T.ENHANCED_RELATIVE.get("quota_total"),
    },
    # core / long：跨风格精选，风格上限 + 家族 + 公司
    T.BOARD_CORE: {
        "family_cap": T.FAMILY_CAP, "company_cap": T.COMPANY_CAP,
        "style_caps": dict(T.CORE_STYLE_CAPS),
        "enhanced_cap": 0, "convertible_cap": 0,
    },
    T.BOARD_CORE10: {
        "family_cap": T.FAMILY_CAP, "company_cap": T.COMPANY_CAP,
        "style_caps": dict(T.CORE10_STYLE_CAPS),
        "enhanced_cap": 0, "convertible_cap": 0,
    },
    T.BOARD_LONG: {
        "family_cap": T.FAMILY_CAP, "company_cap": T.COMPANY_CAP,
        "style_caps": dict(T.CORE_STYLE_CAPS),
    },
    # 观察/受限：只做展示，不做家族/公司去重（它们是"解释为什么没进正式榜"的榜，
    # 折叠掉同公司第 3 只反而丢掉解释力）
    T.BOARD_WATCH: dict(NO_DEDUPE),
    T.BOARD_LOCKED: dict(NO_DEDUPE),
    # 新锐：与正式榜同一套家族/公司口径
    T.BOARD_ROOKIE: {"family_cap": T.FAMILY_CAP, "company_cap": T.COMPANY_CAP},
}

# ── Stage 6.38：各榜的入口语义（不改变成员、排序与历史 API/CSV/深链）──────
# 用户默认看到的是"这个榜用来做什么"的视图，而不是把每个榜都读成推荐名单。
BOARD_VIEWS: dict[str, dict[str, str]] = {
    T.BOARD_STABLE: {
        "view_mode": "candidate_compare",
        "view_label": "候选对比视图",
        "view_note": "默认打开研究候选对比：正式入选、持仓待核与接近门槛分开；"
                     "待核与研究候选不改变正式榜成员。",
    },
    T.BOARD_ENHANCED: {
        "view_mode": "candidate_compare",
        "view_label": "候选对比视图（含动态研究）",
        "view_note": "正式入选、持仓待核、接近门槛分开展示；动态研究视图只读，"
                     "以同风格单一综合分与动态中位线比较，不改变正式榜。",
    },
    T.BOARD_CORE: {
        "view_mode": "screen_view",
        "view_label": "筛选视角",
        "view_note": "从合格池按规则筛出的核心候选；数量不足是筛选结果，"
                     "不凑满名额、不放宽门槛。",
    },
    T.BOARD_CORE10: {
        "view_mode": "portfolio_tool",
        "view_label": "组合工具",
        "view_note": "组合层工具：需独立家族与相关性分散条件；不满足时明确提示，"
                     "不把 1 只基金或高相关组合表述为分散榜。",
    },
    T.BOARD_LONG: {
        "view_mode": "screen_view",
        "view_label": "筛选视角（长期）",
        "view_note": "按 3/5 年覆盖与长期指标筛出的候选；数量少说明长期证据不足，"
                     "不是名额未满。",
    },
    T.BOARD_WATCH: {
        "view_mode": "status_view",
        "view_label": "实际状态视图",
        "view_note": "质量合格但当期买不到（限购/暂停/封闭）；按实际状态查看，"
                     "已证持仓超限单独标红，不混入可投列表。",
    },
    T.BOARD_LOCKED: {
        "view_mode": "status_view",
        "view_label": "实际状态视图（持有期）",
        "view_note": "定开/持有期受限，按实际持有期状态查看；不混入正式可投榜。",
    },
    T.BOARD_ROOKIE: {
        "view_mode": "short_history_view",
        "view_label": "短历史视图",
        "view_note": "成立 1–3 年、缺 3 年窗口；短样本不确定性高，"
                     "无冻结持仓风险结论时明确标注。",
    },
}

# 把 cap / dedupe / view 挂到每条契约上（catalog() 返回 dict(row)，API 自动带出）。
# 只增键，不删不改既有键，保持 API 输出结构兼容。
_MISSING = [r["board"] for r in BOARDS
            if r["board"] not in DISPLAY_CAPS or r["board"] not in DEDUPE_POLICIES]
if _MISSING:  # 新增榜时必须同时声明配额口径，否则在这里炸掉而不是静默给 0
    raise ValueError("board_catalog: 缺少配额口径 %s" % ",".join(_MISSING))
for _row in BOARDS:
    _row["cap"] = DISPLAY_CAPS[_row["board"]]
    _row["dedupe"] = dict(DEDUPE_POLICIES[_row["board"]])
    _row.update(BOARD_VIEWS.get(_row["board"], {}))


def display_cap(board: str) -> int:
    """该榜的展示上限；未知榜返回 0（不猜）。"""
    return int(DISPLAY_CAPS.get(board, 0))


def dedupe_policy(board: str) -> dict[str, Any]:
    """该榜的去重口径（副本，调用方可随意修改）；未知榜返回空口径。"""
    return dict(DEDUPE_POLICIES.get(board, NO_DEDUPE))


def view_meta(board: str | None) -> dict[str, str]:
    """该榜的入口语义（view_mode/view_label/view_note）；未知榜返回空 dict。"""
    return dict(BOARD_VIEWS.get(str(board or ""), {}))


def caps() -> dict[str, int]:
    return dict(DISPLAY_CAPS)

def catalog(board: str | None = None) -> dict[str, Any] | list[dict[str, Any]]:
    """返回榜单契约；指定 board 时返回单条，未知 board 返回空 dict。"""
    if board:
        for row in BOARDS:
            if row["board"] == board:
                return dict(row)
        return {}
    return [dict(r) for r in BOARDS]


def labels() -> dict[str, str]:
    return {r["board"]: r["label"] for r in BOARDS}
