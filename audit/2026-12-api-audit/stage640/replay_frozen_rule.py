# -*- coding: utf-8 -*-
"""Stage 6.40 补证：Gen112/115/116/118 冻结输入按新表现规则逐只回放（只读）。

输入只取 screen_run_input 的冻结 JSON；不重新读取当前指标。
注意：旧输入 metric_json 未保存 basis_quality/unconfirmed_steps，旧风格快照
与当前份额字母表也不是冻结值；回放对数值/窗口/规则可完整复算，这两类
证据强度限制单列。脚本不写生产库。
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from collections import Counter
from pathlib import Path

from fundana.screen import performance as P

DB = "file:/app/var/db/fundana.db?mode=ro&uri=true"
GENS = (112, 115, 116, 118)


def load_cands(conn, run_id):
    rows = conn.execute(
        "SELECT * FROM screen_run_input WHERE run_id=? ORDER BY fcode", (run_id,)).fetchall()
    # 旧输入未冻结基金简称；_is_open_end 的 ETF/LOF 名称检查使用当前 fund.name。
    # 这是回放证据边界之一（见 limitations），其余字段全部来自冻结输入。
    names = {r["fcode"]: r["name"] for r in conn.execute(
        "SELECT fcode, name FROM fund").fetchall()}
    out = []
    for r in rows:
        try:
            metrics = {int(k): v for k, v in json.loads(r["metric_json"] or "{}").items()}
        except Exception:
            metrics = {}
        try:
            flags = json.loads(r["metric_flags_json"] or "[]")
        except Exception:
            flags = []
        out.append({
            "fcode": r["fcode"], "name": names.get(r["fcode"]),
            "identity_status": r["identity_status"],
            "estab_date": r["estab_date"], "family_id": r["family_id"],
            "asset_scale_billion": r["asset_scale_billion"],
            "share_scale_billion": r["share_scale_billion"],
            "recurring_fee_pct": r["recurring_fee_pct"],
            "purchase_fee_pct": r["purchase_fee_pct"],
            "max_sub_fee_pct": r["max_sub_fee_pct"],
            "has_discount": bool(r["has_discount"]),
            "manager_tenure_min_days": r["manager_tenure_min_days"],
            "effective_days": r["effective_days"], "lockup_type": r["lockup_type"],
            "buyable_state": r["buyable_state"], "purchase_status": r["purchase_status"],
            "nav_points": r["nav_points"], "freshness_days": r["freshness_days"],
            "gap_max_days": r["gap_max_days"], "style_code": r["style_code"],
            "metric_flags": flags, "metrics": metrics,
            "_old_layer": r["layer_reached"],
            "_old_reasons": json.loads(r["reason_codes_json"] or "[]"),
        })
    return out


def replay_gen(conn, gen):
    pub = conn.execute(
        "SELECT generation, publication_id, run_id, nav_as_of, metric_as_of,"
        " screen_contract FROM publication WHERE generation=? AND status='committed'",
        (gen,)).fetchone()
    if not pub:
        return {"generation": gen, "error": "no_publication"}
    run = conn.execute("SELECT * FROM screen_run WHERE run_id=?", (pub["run_id"],)).fetchone()
    cands = load_cands(conn, pub["run_id"])
    # 冻结回放：保留 screen_run_input 当轮 style_code，不用当前风格历史覆盖。
    old_fn = P._style_asof
    P._style_asof = lambda conn, as_of: {}
    try:
        calc = P.evaluate_candidates(conn, cands, run["nav_as_of"])
    finally:
        P._style_asof = old_fn
    picks = {}
    for r in conn.execute(
            "SELECT board, fcode FROM screen_pick WHERE run_id=? ORDER BY board, rank",
            (pub["run_id"],)):
        picks.setdefault(r["board"], []).append(r["fcode"])
    # 旧「正式发布」名单 = 稳健 + 增强（published_count 口径）；旧 L9 通过 = 全部
    # layer_reached='L9' and passed=1（含核心/长期交叉与无 pick 的 3 只）；八榜并集含观察/受限/新锐。
    old_formal = set(picks.get("bond_stable", [])) | set(picks.get("bond_enhanced", []))
    old_l9 = {r["fcode"] for r in conn.execute(
        "SELECT fcode FROM screen_decision WHERE run_id=? AND layer_reached='L9'"
        " AND passed=1", (pub["run_id"],))}
    old_union = {c for v in picks.values() for c in v}
    selected = set(calc["selected_codes"])
    cby = {c["fcode"]: c for c in cands}
    by_old_layer = Counter()
    by_old_board = Counter()
    old_out_new = []
    new_from_outside = []
    for c in cands:
        code = c["fcode"]
        if code in selected:
            by_old_layer[c["_old_layer"]] += 1
            boards = [b for b, cs in picks.items() if code in cs]
            if not boards:
                by_old_board["not_on_any_old_board"] += 1
            else:
                for b in boards:
                    by_old_board[b] += 1
    for code in sorted(old_formal - selected):
        d = calc["decisions"].get(code, {})
        old_out_new.append({"fcode": code, "layer": cby[code]["_old_layer"],
                            "reasons": d.get("reasons") or [],
                            "annual_3y_pct": (d.get("scores") or {}).get("annual_3y_pct"),
                            "mdd_3y_pct": (d.get("scores") or {}).get("mdd_3y_pct")})
    for code in sorted(selected - old_union):
        d = calc["decisions"].get(code, {})
        old = cby[code]
        if len(new_from_outside) < 20:
            new_from_outside.append({
                "fcode": code, "old_layer": old.get("_old_layer"),
                "old_style": old.get("style_code"),
                "style_code": d.get("style_code"),
                "annual_3y_pct": (d.get("scores") or {}).get("annual_3y_pct"),
                "mdd_3y_pct": (d.get("scores") or {}).get("mdd_3y_pct"),
                "purchase_status": old.get("purchase_status"),
                "buyable_state": old.get("buyable_state"),
            })
    reasons = Counter()
    for d in calc["decisions"].values():
        reasons.update(d.get("reasons") or [])

    def _purchase_counts(codes):
        out = Counter()
        for code in codes:
            c = cby.get(code) or {}
            out[str(c.get("buyable_state"))] += 1
        return dict(out)

    def _purchase_status_counts(codes):
        out = Counter()
        for code in codes:
            c = cby.get(code) or {}
            out[str(c.get("purchase_status"))] += 1
        return dict(out)

    lifecycle = {r["fcode"]: dict(r) for r in conn.execute(
        "SELECT fcode, status, effective_date, last_nav_date FROM fund_lifecycle"
        " WHERE fcode IN (SELECT fcode FROM screen_pick WHERE run_id=?)", (pub["run_id"],))}
    return {
        "generation": gen, "publication_id": pub["publication_id"], "run_id": pub["run_id"],
        "nav_as_of": pub["nav_as_of"], "metric_as_of": pub["metric_as_of"],
        "old_screen_contract": pub["screen_contract"],
        "counts": {
            "frozen_inputs": len(cands),
            "old_picks_union": len(old_union),
            "old_formal": len(old_formal),
            "old_l9_pass": len(old_l9),
            "new_eligible_representatives": calc["reps_n"],
            "new_evaluated": calc["evaluated_n"],
            "new_selected": len(selected),
            "old_formal_kept": len(old_formal & selected),
            "old_formal_left_out": len(old_formal - selected),
            "old_l9_kept": len(old_l9 & selected),
            "old_l9_left_out": len(old_l9 - selected),
            "new_selected_from_old_formal": len(selected & old_formal),
            "new_selected_from_old_l9": len(selected & old_l9),
            "new_selected_from_old_union": len(selected & old_union),
            "new_selected_not_on_any_old_board": len(selected - old_union),
            "new_selected_lifecycle_events": len(selected & set(lifecycle)),
        },
        "old_formal_kept": sorted(old_formal & selected),
        "old_formal_left_out": old_out_new,
        "old_l9_left_out": sorted(old_l9 - selected),
        "new_selected_by_old_layer": dict(sorted(by_old_layer.items())),
        "new_selected_by_old_board": dict(sorted(by_old_board.items())),
        "new_selected_not_old_board_examples": new_from_outside,
        "new_selected_purchase_status": _purchase_status_counts(selected),
        "new_selected_buyable_state": _purchase_counts(selected),
        "old_formal_purchase_status": _purchase_status_counts(old_formal),
        "old_formal_buyable_state": _purchase_counts(old_formal),
        "selected_lifecycle": {k: lifecycle[k] for k in sorted(selected & set(lifecycle))},
        "new_style_counts": dict(Counter(
            d["style_code"] for code, d in calc["decisions"].items() if code in selected)),
        "reason_counts": dict(reasons.most_common()),
        "category_stats": calc["category_stats"],
        "limitations": [
            "旧 screen_run_input.metric_json 未保存 basis_quality/unconfirmed_steps；回放按冻结数值/窗口/旗标计算，不能补证这两列。",
            "旧输入未冻结 fund_share_class.class_letter；机构份额排除使用当前份额字母表，可能与当时不同。",
            "旧输入未冻结基金简称；ETF/LOF 名称检查使用当前 fund.name，其余字段来自冻结输入。",
            "冻结输入 family_id 来自当时 share_class；同基金代表份额规则按该 family 回放。",
        ],
        "selected_codes": sorted(selected),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=DB)
    ap.add_argument("--out", default="/out/frozen_replay_result.json")
    args = ap.parse_args()
    conn = sqlite3.connect(args.db, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    gens = [replay_gen(conn, g) for g in GENS]
    out = {
        "stage": "6.40", "scope": "frozen screen_run_input replay against performance_v1",
        "generations": gens,
        "validation": {"production_mutated": False, "strict_estimation": "numeric/window/rule complete; see limitations"},
    }
    text = json.dumps(out, ensure_ascii=False, indent=2)
    Path(args.out).write_text(text, encoding="utf-8")
    print(json.dumps([{k: g.get(k) for k in ("generation", "counts", "old_formal_kept",
                                              "old_formal_left_out", "new_style_counts",
                                              "new_selected_purchase_status",
                                              "new_selected_buyable_state")}
                      for g in gens], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
