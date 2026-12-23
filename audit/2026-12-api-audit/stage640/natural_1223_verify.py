# -*- coding: utf-8 -*-
"""Stage 6.40: 2026-12-23 22:50 自然调度窗口核验（只读）。"""
import json
import sqlite3

DB = "file:/app/var/db/fundana.db?mode=ro&uri=true"
RUN = "20261223T225000-daily-3d3b1a"
c = sqlite3.connect(DB, timeout=30)
c.row_factory = sqlite3.Row
c.execute("PRAGMA query_only=ON")


def one(sql, args=()):
    r = c.execute(sql, args).fetchone()
    return dict(r) if r else None


def rows(sql, args=()):
    return [dict(r) for r in c.execute(sql, args).fetchall()]


run = one("select run_id,mode,status,started_at,finished_at,code_version,notes from run where run_id=?", (RUN,))
stages = rows("select seq,stage,status,recorded_at,detail_json from run_stage where run_id=? order by seq", (RUN,))
for s in stages:
    try:
        s["detail"] = json.loads(s.pop("detail_json") or "{}")
    except Exception:  # noqa: BLE001
        s["detail"] = {}

pub = one("select generation,publication_id,run_id,nav_as_of,metric_as_of,created_at,status,screen_contract,manifest_sha256,context_id from publication order by generation desc limit 1")
gate = one("select publication_id,run_id,status,blocks_json,warnings_json,checks_json,created_at from publication_gate where publication_id=?", (pub["publication_id"],)) if pub else None
if gate:
    for k in ("blocks_json", "warnings_json", "checks_json"):
        try:
            gate[k[:-5]] = json.loads(gate.pop(k) or "[]")
        except Exception:  # noqa: BLE001
            pass
screen = one("select run_id,mode,status,started_at,finished_at,code_version,notes from run where run_id=?", (pub["run_id"],)) if pub else None

cohorts = rows("select cohort_id,run_id,publication_id,business_date,created_at,is_revision,revision_of from forward_cohort order by created_at desc limit 5")
obs = {}
for cid in ("20261222T200052-screen-3eedde", "20261222T231153-screen-1e6bb1",
            "20261223T231123-screen-9318ce"):
    obs[cid] = rows("select status,horizon_days,count(*) n from forward_observation where cohort_id=? group by status,horizon_days order by horizon_days,status", (cid,))
    obs[cid + "__total"] = c.execute("select count(*) from forward_observation where cohort_id=?", (cid,)).fetchone()[0]

fwd_stage = next((s for s in stages if s["stage"] == "forward"), None)
out = {
    "run": run,
    "stages_total": len(stages),
    "stages_tail": [{"seq": s["seq"], "stage": s["stage"], "status": s["status"],
                     "recorded_at": s["recorded_at"],
                     "detail": s["detail"] if s["stage"] in
                     ("screen", "publish_signature", "publish_precheck", "publish",
                      "publish_verify", "forward", "raw_evidence", "maintenance")
                     else None} for s in stages[-12:]],
    "screen_run": screen,
    "publication": pub,
    "publication_gate": {k: gate[k] for k in ("status", "blocks", "warnings", "created_at")} if gate else None,
    "cohorts_recent": cohorts,
    "forward_observations": obs,
    "forward_stage": fwd_stage,
    "max_generation": c.execute("select max(generation) from publication").fetchone()[0],
}
open("/tmp/natural_1223_verify_result.json", "w", encoding="utf-8").write(
    json.dumps(out, ensure_ascii=False, indent=2))
print(json.dumps({k: out[k] for k in ("run", "publication", "publication_gate", "forward_stage",
                                       "forward_observations", "max_generation")}, ensure_ascii=False, indent=2))
