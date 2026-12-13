#!/usr/bin/env python3
"""D-119 / F-105~F-109 生产只读对账：前瞻（forward）唯一经济观察。

跑法（容器内，只读，绝不写库）：
    docker exec -i fundana-api python - < reconcile_forward.py > reconcile.json

连接串必须是 file:...?mode=ro + uri=True。不用 immutable=1：那会跳过 WAL，
读到的是旧快照，对账数字就不可信了。

回答六个问题：
1. forward_observation / forward_member / forward_observation_revision 真实行数；
2. 按 (cohort, fcode, horizon) 去重前后的行数（旧 JOIN 扇出到底放大多少）；
3. 23,428 行差额的真实来源拆解（哪些 cohort / role / matched_to 贡献）；
4. 12 个成熟 cohort 与前端「正式成熟 1,440」「25 cohort」的关系；
5. input_hash 的 NULL 占比（0069 加列但没接线）；
6. 可用于后续研究的经济观察集合大小（去重、成熟、非修订 cohort）。
"""
import json
import sqlite3

DB = "file:/app/var/db/fundana.db?mode=ro"


def main() -> dict:
    conn = sqlite3.connect(DB, uri=True)
    conn.row_factory = sqlite3.Row

    def one(sql, args=()):
        row = conn.execute(sql, args).fetchone()
        return row[0] if row is not None else None

    def rows(sql, args=()):
        return [dict(r) for r in conn.execute(sql, args)]

    def cols(table):
        try:
            return [r[1] for r in conn.execute("PRAGMA table_info(%s)" % table)]
        except sqlite3.Error:
            return []

    out = {"db": DB, "as_of_utc": conn.execute("SELECT datetime('now')").fetchone()[0]}
    out["schema"] = {
        "migrations": one("SELECT COUNT(*) FROM schema_migration"),
        "latest": one("SELECT version FROM schema_migration ORDER BY version DESC LIMIT 1"),
        "has_0071": bool(one(
            "SELECT COUNT(*) FROM schema_migration WHERE version LIKE '0071%'")),
        "observation_columns": cols("forward_observation"),
        "member_columns": cols("forward_member"),
        "revision_columns": cols("forward_observation_revision"),
        "revision_missing_for_F109": [
            c for c in ("formula_contract", "config_hash", "input_hash",
                        "prev_input_hash", "trigger", "supersedes_revision_id")
            if c not in cols("forward_observation_revision")],
        "nav_max_date": one("SELECT MAX(nav_date) FROM fund_nav_daily"),
    }

    # ── 1. 真实行数 ────────────────────────────────────────────────────────
    obs_rows = one("SELECT COUNT(*) FROM forward_observation")
    member_rows = one("SELECT COUNT(*) FROM forward_member")
    out["inventory"] = {
        "forward_cohort": one("SELECT COUNT(*) FROM forward_cohort"),
        "forward_cohort_non_revision": one(
            "SELECT COUNT(*) FROM forward_cohort WHERE COALESCE(is_revision,0)=0"),
        "forward_cohort_revision": one(
            "SELECT COUNT(*) FROM forward_cohort WHERE COALESCE(is_revision,0)=1"),
        "forward_member": member_rows,
        "forward_observation": obs_rows,
        "forward_observation_revision": one(
            "SELECT COUNT(*) FROM forward_observation_revision"),
    }

    # ── 2. 去重前后 ────────────────────────────────────────────────────────
    distinct_obs = one("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id, fcode, horizon_days"
                       " FROM forward_observation)")
    distinct_member = one("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id, fcode"
                          " FROM forward_member)")
    joined_all = one("SELECT COUNT(*) FROM forward_observation o"
                     " JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode")
    joined_legacy = one("SELECT COUNT(*) FROM forward_observation o"
                        " JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode"
                        " JOIN forward_cohort c ON c.cohort_id=o.cohort_id"
                        " WHERE c.created_at < '2026-12-12'")
    obs_legacy = one("SELECT COUNT(*) FROM forward_observation o"
                     " JOIN forward_cohort c ON c.cohort_id=o.cohort_id"
                     " WHERE c.created_at < '2026-12-12'")
    out["dedupe"] = {
        "observation_rows": obs_rows,
        "observation_distinct_keys": distinct_obs,
        "member_rows": member_rows,
        "member_distinct_pairs": distinct_member,
        "joined_rows_legacy_style": joined_all,
        "fanout_excess_rows": joined_all - obs_rows,
        "fanout_excess_pct": round(100.0 * (joined_all - obs_rows) / obs_rows, 3) if obs_rows else None,
        "legacy_window_created_before_2026_12_12": {
            "observation_rows": obs_legacy,
            "joined_rows": joined_legacy,
            "diff": joined_legacy - obs_legacy,
            "diff_per_horizon": (joined_legacy - obs_legacy) / 4.0,
        },
        "observations_without_member": one(
            "SELECT COUNT(*) FROM forward_observation o WHERE NOT EXISTS ("
            " SELECT 1 FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode)"),
        "member_pairs_without_observation": one(
            "SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id, fcode FROM forward_member) m"
            " WHERE NOT EXISTS (SELECT 1 FROM forward_observation o"
            "  WHERE o.cohort_id=m.cohort_id AND o.fcode=m.fcode)"),
    }

    # ── 3. 差额来源拆解 ────────────────────────────────────────────────────
    out["fanout_sources"] = {
        "by_role": rows("SELECT role, COUNT(*) AS member_rows, COUNT(DISTINCT fcode) AS fcodes"
                        " FROM forward_member GROUP BY role ORDER BY member_rows DESC"),
        "multi_role_pairs": one(
            "SELECT COUNT(*) FROM (SELECT cohort_id, fcode FROM forward_member"
            " GROUP BY 1,2 HAVING COUNT(DISTINCT role) > 1)"),
        "role_combos": rows(
            "SELECT roles, COUNT(*) AS pairs FROM ("
            "  SELECT cohort_id, fcode, GROUP_CONCAT(DISTINCT role) AS roles"
            "  FROM forward_member GROUP BY 1,2) GROUP BY roles ORDER BY pairs DESC"),
        "extra_rows_from_multi_role": one(
            "SELECT COALESCE(SUM(n - 1),0) FROM ("
            "  SELECT cohort_id, fcode, COUNT(*) AS n FROM forward_member GROUP BY 1,2)"),
        "extra_rows_within_control_risk_matched_to": one(
            "SELECT COALESCE(SUM(n - 1),0) FROM (SELECT cohort_id, fcode, COUNT(*) AS n"
            "  FROM forward_member WHERE role='control_risk' GROUP BY 1,2 HAVING n > 1)"),
        "pairs_with_control_risk_multiple_matched_to": one(
            "SELECT COUNT(*) FROM (SELECT cohort_id, fcode FROM forward_member"
            "  WHERE role='control_risk' GROUP BY 1,2 HAVING COUNT(*) > 1)"),
        "max_member_rows_per_pair": one(
            "SELECT MAX(n) FROM (SELECT cohort_id, fcode, COUNT(*) AS n"
            "  FROM forward_member GROUP BY 1,2)"),
        "repeat_histogram": rows(
            "SELECT n AS member_rows_per_pair, COUNT(*) AS pairs FROM ("
            "  SELECT cohort_id, fcode, COUNT(*) AS n FROM forward_member GROUP BY 1,2)"
            " GROUP BY n ORDER BY n"),
        "top_cohorts_by_excess": rows(
            "WITH mc AS (SELECT cohort_id, fcode, COUNT(*) AS n FROM forward_member GROUP BY 1,2)"
            " SELECT o.cohort_id, COUNT(*) AS observation_rows, SUM(mc.n) AS joined_rows,"
            "        SUM(mc.n) - COUNT(*) AS excess_rows"
            " FROM forward_observation o"
            " JOIN mc ON mc.cohort_id=o.cohort_id AND mc.fcode=o.fcode"
            " GROUP BY o.cohort_id ORDER BY excess_rows DESC LIMIT 15"),
        "top_fcodes_by_excess": rows(
            "SELECT o.fcode, COUNT(*) AS observation_rows, SUM(mc.n) AS joined_rows,"
            "        SUM(mc.n) - COUNT(*) AS excess_rows"
            " FROM forward_observation o"
            " JOIN (SELECT cohort_id, fcode, COUNT(*) AS n FROM forward_member GROUP BY 1,2) mc"
            "   ON mc.cohort_id=o.cohort_id AND mc.fcode=o.fcode"
            " GROUP BY o.fcode ORDER BY excess_rows DESC LIMIT 10"),
    }

    # ── 4. 成熟口径 ────────────────────────────────────────────────────────
    by_status = rows("SELECT horizon_days, status, COUNT(*) AS n FROM forward_observation"
                     " GROUP BY 1,2 ORDER BY 1,2")
    matured_cohorts = one("SELECT COUNT(DISTINCT cohort_id) FROM forward_observation"
                          " WHERE status='matured'")
    matured_all = one("SELECT COUNT(*) FROM forward_observation WHERE status='matured'")
    matured_formal = one(
        "SELECT COUNT(*) FROM forward_observation o"
        " WHERE o.status='matured' AND EXISTS (SELECT 1 FROM forward_member m"
        "   WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode AND m.role='formal')")
    matured_formal_30 = one(
        "SELECT COUNT(*) FROM forward_observation o"
        " WHERE o.status='matured' AND o.horizon_days=30 AND EXISTS (SELECT 1 FROM forward_member m"
        "   WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode AND m.role='formal')")
    out["maturity"] = {
        "by_horizon_status": by_status,
        "matured_observations_all_roles": matured_all,
        "matured_distinct_cohorts": matured_cohorts,
        "matured_formal_observations": matured_formal,
        "matured_formal_observations_30d": matured_formal_30,
        "matured_distinct_decision_months": one(
            "SELECT COUNT(DISTINCT substr(c.business_date,1,7)) FROM forward_observation o"
            " JOIN forward_cohort c ON c.cohort_id=o.cohort_id"
            " WHERE o.status='matured'"),
        "frontend_semantics": {
            "cohorts_card": "forward_cohort 非修订数（25 = 26 - 1 个 is_revision=1）",
            "matured_formal_card": "matured 且 role=formal 的观察数（1,440，全部 30d）",
            "not_ready_card": "summary.rows[].status_counts.not_ready 之和（每 cohort×horizon 去重后）",
            "note": "「成熟正式观测 1,440」与「cohort 25」是两个不同集合：前者是观察行，"
                    "后者是批次；24,979 是所有角色（含对照）的成熟观察。",
        },
        "matured_formal_by_cohort": rows(
            "SELECT o.cohort_id, COUNT(*) AS n FROM forward_observation o"
            " WHERE o.status='matured' AND EXISTS (SELECT 1 FROM forward_member m"
            "   WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode AND m.role='formal')"
            " GROUP BY 1 ORDER BY n DESC"),
    }

    # ── 5. input_hash ──────────────────────────────────────────────────────
    total = one("SELECT COUNT(*) FROM forward_observation")
    nulls = one("SELECT COUNT(*) FROM forward_observation WHERE input_hash IS NULL")
    out["input_hash"] = {
        "rows": total,
        "null_rows": nulls,
        "null_pct": round(100.0 * nulls / total, 4) if total else None,
        "distinct_values": one("SELECT COUNT(DISTINCT input_hash) FROM forward_observation"),
        "earliest_computed_at": one("SELECT MIN(computed_at) FROM forward_observation"),
        "latest_computed_at": one("SELECT MAX(computed_at) FROM forward_observation"),
        "last_attempted_range": [
            one("SELECT MIN(last_attempted_at) FROM forward_observation"),
            one("SELECT MAX(last_attempted_at) FROM forward_observation")],
        "revision_new_input_hash_null": one(
            "SELECT COUNT(*) FROM forward_observation_revision WHERE new_input_hash IS NULL"),
        "verdict": "字段存在 ≠ 已接线：0069 只加列，evaluate 直到 0f23e38 才开始写指纹；"
                   "历史行保持 NULL = unknown，禁止批量回填。",
    }

    # ── 6. 可用于研究的经济观察集合 ────────────────────────────────────────
    usable_where = ("o.status='matured' AND o.total_return_pct IS NOT NULL"
                    " AND COALESCE(c.is_revision,0)=0")
    months = [r["m"] for r in rows(
        "SELECT DISTINCT substr(c.business_date,1,7) AS m FROM forward_observation o"
        " JOIN forward_cohort c ON c.cohort_id=o.cohort_id WHERE " + usable_where
        + " ORDER BY m")]
    out["research_set"] = {
        "definition": "status=matured + total_return_pct 非空 + 非同日修订 cohort，"
                      "按 (cohort,fcode,horizon) 去重（PK 已保证唯一）",
        "observations": one("SELECT COUNT(*) FROM forward_observation o"
                            " JOIN forward_cohort c ON c.cohort_id=o.cohort_id"
                            " WHERE " + usable_where),
        "by_horizon": rows("SELECT o.horizon_days, COUNT(*) AS n FROM forward_observation o"
                           " JOIN forward_cohort c ON c.cohort_id=o.cohort_id"
                           " WHERE " + usable_where + " GROUP BY 1 ORDER BY 1"),
        "distinct_funds": one("SELECT COUNT(DISTINCT o.fcode) FROM forward_observation o"
                              " JOIN forward_cohort c ON c.cohort_id=o.cohort_id"
                              " WHERE " + usable_where),
        "distinct_cohorts": one("SELECT COUNT(DISTINCT o.cohort_id) FROM forward_observation o"
                                " JOIN forward_cohort c ON c.cohort_id=o.cohort_id"
                                " WHERE " + usable_where),
        "decision_months": months,
        "formal_observations": one(
            "SELECT COUNT(*) FROM forward_observation o"
            " JOIN forward_cohort c ON c.cohort_id=o.cohort_id"
            " WHERE " + usable_where + " AND EXISTS (SELECT 1 FROM forward_member m"
            "  WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode AND m.role='formal')"),
        "control_style_observations": one(
            "SELECT COUNT(*) FROM forward_observation o"
            " JOIN forward_cohort c ON c.cohort_id=o.cohort_id"
            " WHERE " + usable_where + " AND EXISTS (SELECT 1 FROM forward_member m"
            "  WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode AND m.role='control_style')"),
        "control_risk_observations": one(
            "SELECT COUNT(*) FROM forward_observation o"
            " JOIN forward_cohort c ON c.cohort_id=o.cohort_id"
            " WHERE " + usable_where + " AND EXISTS (SELECT 1 FROM forward_member m"
            "  WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode AND m.role='control_risk')"),
        "caveat": ("独立决策月份仅 %d 个（%s），LEVEL_3 门槛（≥12 月且 ≥100 样本）远未达到；"
                   "该集合只能做研究，不能当策略有效证据。"
                   % (len(months), "、".join(months))),
    }
    conn.close()
    return out


if __name__ == "__main__":
    print(json.dumps(main(), ensure_ascii=False, indent=2))
