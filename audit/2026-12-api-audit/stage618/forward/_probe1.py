# -*- coding: utf-8 -*-
import json, sqlite3
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
q = lambda s, p=(): [dict(r) for r in con.execute(s, p).fetchall()]
out = {}
out["per_cohort"] = q("""
SELECT c.cohort_id, c.business_date, c.created_at, c.is_revision,
 (SELECT COUNT(*) FROM forward_member m WHERE m.cohort_id=c.cohort_id) member_rows,
 (SELECT COUNT(DISTINCT m.fcode) FROM forward_member m WHERE m.cohort_id=c.cohort_id) member_pairs,
 (SELECT COUNT(*) FROM forward_observation o WHERE o.cohort_id=c.cohort_id) obs_rows,
 (SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE o.cohort_id=c.cohort_id) fanout_rows,
 (SELECT COUNT(*) FROM forward_observation o WHERE o.cohort_id=c.cohort_id AND o.status='matured') matured,
 (SELECT COUNT(*) FROM forward_member m WHERE m.cohort_id=c.cohort_id AND m.role='formal') formal_rows,
 (SELECT COUNT(*) FROM forward_member m WHERE m.cohort_id=c.cohort_id AND m.role='control_style') style_rows,
 (SELECT COUNT(*) FROM forward_member m WHERE m.cohort_id=c.cohort_id AND m.role='control_risk') risk_rows
FROM forward_cohort c ORDER BY c.created_at""")
out["dup_pair_role_combo"] = q("""
WITH d AS (SELECT cohort_id, fcode, COUNT(*) c FROM forward_member GROUP BY 1,2 HAVING COUNT(*)>1)
SELECT (SELECT group_concat(r, '+') FROM (SELECT DISTINCT m2.role r FROM forward_member m2 WHERE m2.cohort_id=d.cohort_id AND m2.fcode=d.fcode ORDER BY r)) roles,
       COUNT(*) pairs, SUM(d.c-1) extra_member_rows
FROM d GROUP BY 1 ORDER BY 2 DESC""")
out["dup_extra_by_cohort"] = q("""
WITH d AS (SELECT cohort_id, fcode, COUNT(*)-1 e FROM forward_member GROUP BY 1,2 HAVING COUNT(*)>1)
SELECT cohort_id, SUM(e) extra_member_rows, SUM(e)*4 extra_join_rows FROM d GROUP BY 1 ORDER BY 2 DESC LIMIT 12""")
out["hist"] = q("""
SELECT
 (SELECT COUNT(*) FROM forward_observation o JOIN forward_cohort c ON c.cohort_id=o.cohort_id WHERE c.created_at < '2026-12-12') a,
 (SELECT COUNT(*) FROM forward_observation o JOIN forward_cohort c ON c.cohort_id=o.cohort_id JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE c.created_at < '2026-12-12') b""")
out["risk_dup"] = q("""
WITH d AS (SELECT cohort_id, fcode, COUNT(*) c FROM forward_member WHERE role='control_risk' GROUP BY 1,2 HAVING COUNT(*)>1)
SELECT COUNT(*) pairs, SUM(c-1) extra FROM d""")
out["multi_role_pairs"] = q("SELECT COUNT(*) pairs FROM (SELECT cohort_id, fcode FROM forward_member GROUP BY 1,2 HAVING COUNT(DISTINCT role)>1)")
out["rev_reason"] = q("SELECT reason, COUNT(*) n FROM forward_observation_revision GROUP BY 1 ORDER BY 2 DESC")
out["rev_sample"] = q("SELECT observation_id, revision_no, is_initial, prev_status, new_status, inputs_version, computed_at, reason FROM forward_observation_revision ORDER BY computed_at DESC LIMIT 5")
out["obs_time_spread"] = q("SELECT MIN(computed_at) a, MAX(computed_at) b, MIN(last_attempted_at) c, MAX(last_attempted_at) d, MIN(last_value_changed_at) e, MAX(last_value_changed_at) f FROM forward_observation")
out["cohort_freeze_sample"] = q("SELECT cohort_id, formula_contract, freeze_json FROM forward_cohort ORDER BY created_at DESC LIMIT 2")
out["member_role_totals"] = q("SELECT role, COUNT(*) n, COUNT(DISTINCT cohort_id||'|'||fcode) pairs FROM forward_member GROUP BY 1")
print(json.dumps(out, ensure_ascii=False, default=str, indent=1))
