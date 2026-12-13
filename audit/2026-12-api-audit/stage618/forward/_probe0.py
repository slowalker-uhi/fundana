# -*- coding: utf-8 -*-
import json, sqlite3
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
q = lambda s, p=(): con.execute(s, p).fetchall()
out = {}
out["schema"] = [r[0] for r in q("SELECT version FROM schema_migration ORDER BY version DESC LIMIT 3")]
out["counts"] = {t: q("SELECT COUNT(*) FROM " + t)[0][0] for t in
  ("forward_cohort","forward_member","forward_observation","forward_observation_revision")}
out["obs_cols"] = [r[1] for r in q("PRAGMA table_info(forward_observation)")]
out["rev_cols"] = [r[1] for r in q("PRAGMA table_info(forward_observation_revision)")]
out["member_rows_per_pair"] = [dict(r) for r in q(
  "SELECT n, COUNT(*) pairs FROM (SELECT cohort_id, fcode, COUNT(*) n FROM forward_member GROUP BY 1,2) GROUP BY 1 ORDER BY 1 DESC LIMIT 12")]
out["fanout"] = q("SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode")[0][0]
out["obs_total"] = q("SELECT COUNT(*) FROM forward_observation")[0][0]
out["distinct_pairs_obs"] = q("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id, fcode FROM forward_observation)")[0][0]
out["distinct_pairs_member"] = q("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id, fcode FROM forward_member)")[0][0]
out["pairs_without_obs"] = q("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id,fcode FROM forward_member EXCEPT SELECT DISTINCT cohort_id,fcode FROM forward_observation)")[0][0]
out["pairs_without_member"] = q("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id,fcode FROM forward_observation EXCEPT SELECT DISTINCT cohort_id,fcode FROM forward_member)")[0][0]
out["by_status"] = [dict(r) for r in q("SELECT status, horizon_days, COUNT(*) n FROM forward_observation GROUP BY 1,2 ORDER BY 2,1")]
out["cohorts"] = q("SELECT COUNT(*) FROM forward_cohort")[0][0]
out["matured_cohorts"] = q("SELECT COUNT(DISTINCT cohort_id) FROM forward_observation WHERE status='matured'")[0][0]
out["matured_obs"] = q("SELECT COUNT(*) FROM forward_observation WHERE status='matured'")[0][0]
out["matured_pairs"] = q("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id,fcode FROM forward_observation WHERE status='matured')")[0][0]
out["matured_formal_obs"] = q("SELECT COUNT(*) FROM forward_observation o WHERE o.status='matured' AND EXISTS(SELECT 1 FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode AND m.role='formal')")[0][0]
out["matured_formal_obs_by_h"] = [dict(r) for r in q("SELECT o.horizon_days h, COUNT(*) n FROM forward_observation o WHERE o.status='matured' AND EXISTS(SELECT 1 FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode AND m.role='formal') GROUP BY 1")]
out["input_hash"] = dict(q("SELECT COUNT(*), SUM(input_hash IS NULL), COUNT(DISTINCT input_hash) FROM forward_observation")[0])
out["time_cols"] = dict(q("SELECT COUNT(*), SUM(last_attempted_at IS NULL), SUM(last_value_changed_at IS NULL) FROM forward_observation")[0])
out["revision_stats"] = dict(q("SELECT COUNT(*), COUNT(DISTINCT observation_id), SUM(is_initial) FROM forward_observation_revision")[0])
out["nav"] = dict(q("SELECT MAX(nav_date) FROM fund_nav_daily")[0])
out["rev_inputs_version_null"] = q("SELECT SUM(inputs_version IS NULL), COUNT(*) FROM forward_observation_revision")[0][:]
out["rev_inputs_version_kind"] = [dict(r) for r in q("SELECT CASE WHEN inputs_version LIKE '%gen%' OR inputs_version LIKE '%2026%' THEN 'looks_pub' ELSE 'other' END k, COUNT(*) n FROM forward_observation_revision GROUP BY 1")]
print(json.dumps(out, ensure_ascii=False, default=str, indent=1))
