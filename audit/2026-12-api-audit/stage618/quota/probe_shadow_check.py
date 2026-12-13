"""D-118 生产只读探针：Gen102 各榜 selected / cap / shadow_selected / held_back。

只读：sqlite3 URI mode=ro（不用 immutable=1，避免把 WAL ��的已提交页当不存在）。
不写库、不改任何行。cap 取自 D-118 决策（本仓库 board_catalog.DISPLAY_CAPS）：
生产镜像 fundana:1.0.29 早于本次改动，容器内 import 拿到的是旧 catalog，所以
cap 在脚本里显式列出，避免"用旧代码验证新口径"。

合格窗口的重建只在 run 内可用（_dropped 里有被截断的尾部 code）。历史 run 的
screen_run.board_trim_json 只保留了 per-reason 计数与前 20 个样例 code，因此
这里做"计数级"重建：
    eligible = selected + trim_n(该榜的配额截断原因)
    shadow   = min(cap, eligible)
截断是前缀截取，所以 counting 级重建与逐 code 重建的规模一致。
"""
import json
import sqlite3

DB = "file:/app/var/db/fundana.db?mode=ro"
PUB = "414f6da355584fa7be935d61eb20e5ff"

# 榜 -> (cap, 该榜的配额截断原因)
CAPS = {
    "bond_stable": (50, "formal_target_trim"),
    "bond_enhanced": (50, "formal_target_trim"),
    "bond_core": (50, None),
    "bond_core10": (10, None),
    "bond_long": (20, None),
    "bond_watch": (150, None),
    "bond_locked": (60, None),
    "bond_rookie": (30, None),
}

conn = sqlite3.connect(DB, uri=True)
conn.row_factory = sqlite3.Row

pub = conn.execute(
    "SELECT publication_id, run_id, generation, created_at, status, nav_as_of,"
    " metric_as_of FROM publication WHERE publication_id=?", (PUB,)).fetchone()
if pub is None:
    raise SystemExit("publication %s not found" % PUB)
run_id = pub["run_id"]

run = conn.execute(
    "SELECT run_id, universe_count, base_pass_count, formal_count, l9_pass_count,"
    " published_count, board_trim_json FROM screen_run WHERE run_id=?",
    (run_id,)).fetchone()
trim = json.loads(run["board_trim_json"] or "{}")

counts = {r["board"]: r["n"] for r in conn.execute(
    "SELECT board, COUNT(*) AS n FROM screen_pick WHERE run_id=? GROUP BY board",
    (run_id,))}

# 各榜配额截断的计数（board_trim_json 只统计正式双榜）
trim_by_board = {}
for reason, ent in trim.items():
    for board, n in (ent.get("boards") or {}).items():
        trim_by_board.setdefault(board, {})[reason] = n

rows = []
for board, (cap, tail_reason) in CAPS.items():
    selected = int(counts.get(board, 0))
    tail = int((trim_by_board.get(board) or {}).get(tail_reason, 0)) if tail_reason else 0
    eligible = selected + tail
    shadow = min(cap, eligible)
    if shadow < selected:          # 不该发生：影子只扩容
        raise SystemExit("shadow shrinks formal on %s" % board)
    blocked = "insufficient_qualified" if shadow < cap else None
    rows.append({
        "board": board, "cap": cap, "selected": selected,
        "window_tail": tail, "eligible": eligible,
        "shadow_selected": shadow, "gained": shadow - selected,
        "held_back_by_cap": eligible - shadow,
        "blocked_reason": blocked,
        "trim_by_reason": trim_by_board.get(board) or {},
    })

out = {
    "publication_id": pub["publication_id"],
    "run_id": run_id,
    "generation": pub["generation"],
    "created_at": pub["created_at"],
    "nav_as_of": pub["nav_as_of"],
    "metric_as_of": pub["metric_as_of"],
    "universe": run["universe_count"],
    "l9_pass": run["l9_pass_count"],
    "published_count": run["published_count"],
    "mode": "read_only (sqlite uri mode=ro)",
    "boards": rows,
    "published_if_decoupled": (
        sum(r["shadow_selected"] for r in rows
            if r["board"] in ("bond_stable", "bond_enhanced"))),
    "published_now": sum(r["selected"] for r in rows
                         if r["board"] in ("bond_stable", "bond_enhanced")),
    "trim_json_full": trim,
}
print(json.dumps(out, ensure_ascii=False, indent=2))
conn.close()
