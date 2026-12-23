# -*- coding: utf-8 -*-
"""Stage 6.40 交付物构建（1.8.12 收尾）：事实 JSON、截图包、代码审查包与 README 索引。"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
GIT = r"C:\Users\nick\AppData\Local\GitHubDesktop\app-3.7.0\resources\app\git\cmd\git.exe"
DELIV = ROOT / "audit" / "deliverables" / "stage640"
UI = ROOT / "audit" / "ui" / "stage640" / "deployed"
AUDIT = ROOT / "audit" / "2026-12-api-audit" / "stage640"
BASE = "dc705e7"
DEPLOY = "145a812c8329affee2432387bd61c8a84efd1492"
IMAGE = "fundana:1.8.14"
IMAGE_ID = "sha256:75a425b2c92a812ca99389d7c0f8f9d914eb35e5d6e4e03c2e976f1d24ec5105"
CI_RUN = 51219492912
CI_ART_BYTES = 655959
CI_ART_DIGEST = "sha256:b50df237bf61f5fe66ba1ca5b25d65a804dc5f658a49782902e5718d463183ce"
TAG = "v1.8.14"
RELEASE_URL = "https://github.com/slowalker-uhi/fundana/releases/tag/v1.8.14"
BASELINE_IMAGE = "fundana:1.8.13"
BASELINE_IMAGE_ID = "sha256:9ec8a968017fa1083d3229f0f5514f8642040ceff9f0cfb887deecef04033fca"
BASELINE_DEPLOY = "28f43ac3cfc87f9abe2cc81e114338d1024d5fab"


def _git(*args: str) -> str:
    return subprocess.check_output([GIT, "-C", str(ROOT), *args]).decode("utf-8", "replace")


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _write_lf(p: Path, text: str) -> None:
    p.write_text(text.replace("\r\n", "\n"), encoding="utf-8", newline="\n")


def _zip(zip_path: Path, files: list[Path], base: Path) -> None:
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            zf.write(f, str(f.relative_to(base)).replace("\\", "/"))


def _local_full() -> dict:
    summary = AUDIT / "local_test_1813_summary.json"
    if summary.is_file():
        return json.loads(summary.read_text(encoding="utf-8"))
    log = AUDIT / "local_test_1813.log"
    if not log.is_file():
        return {"command": "python -m unittest discover -s tests -t .", "ok": None,
                "note": "local_test_1813.log missing"}
    text = log.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"Ran (\d+) tests in ([\d.]+)s", text)
    ok = "OK (skipped=" in text
    sk = re.search(r"OK \(skipped=(\d+)\)", text)
    return {"command": "python -m unittest discover -s tests -t .",
            "tests": int(m.group(1)) if m else None,
            "seconds": float(m.group(2)) if m else None,
            "skipped": int(sk.group(1)) if sk else None, "ok": bool(ok)}


def main() -> None:
    DELIV.mkdir(parents=True, exist_ok=True)
    checks = json.loads((UI / "checks.json").read_text(encoding="utf-8"))
    facts_ui = json.loads((UI / "facts.json").read_text(encoding="utf-8"))
    frozen = json.loads((AUDIT / "frozen_replay_result.json").read_text(encoding="utf-8"))
    holdout = json.loads((AUDIT / "holdout_forward_result.json").read_text(encoding="utf-8"))
    pit = json.loads((AUDIT / "strict_pit_shadow_result.json").read_text(encoding="utf-8"))
    pending_fam = json.loads((AUDIT / "pending_families_evidence.json").read_text(encoding="utf-8"))
    pit_field = json.loads((AUDIT / "pit_field_shadow_result.json").read_text(encoding="utf-8"))
    stress = json.loads((AUDIT / "pressure_replay_stage640_result.json").read_text(encoding="utf-8"))
    open_items = json.loads((AUDIT / "open_items_evidence.json").read_text(encoding="utf-8"))
    windows = json.loads((AUDIT / "windows_restore_check.json").read_text(encoding="utf-8"))
    pit_prov = json.loads((AUDIT / "pit_provenance_result.json").read_text(encoding="utf-8"))
    holdings_period = json.loads((AUDIT / "holdings_period_consistency.json").read_text(encoding="utf-8"))
    natural2250 = json.loads((AUDIT / "natural_2250_verify_result.json").read_text(encoding="utf-8"))
    heartbeat = json.loads((AUDIT / "scheduler_heartbeat_after_2250.json").read_text(encoding="utf-8"))
    calendar_recheck = json.loads((AUDIT / "calendar_2027_recheck_result.json").read_text(encoding="utf-8"))
    pending_mid = json.loads((AUDIT / "pending_families_midyear_probe_result.json").read_text(encoding="utf-8"))
    external_recheck = json.loads((AUDIT / "external_blocked_rechecks_20261223.json").read_text(encoding="utf-8"))
    anomaly = json.loads((AUDIT / "selected_anomaly_audit_gen121_result.json").read_text(encoding="utf-8"))
    cls_audit = json.loads((AUDIT / "classification_audit_gen121_result.json").read_text(encoding="utf-8"))
    style_impact = json.loads((AUDIT / "style_fix_impact_result.json").read_text(encoding="utf-8"))
    style_decision = json.loads((AUDIT / "style_fix_review_decision_20261223.json").read_text(encoding="utf-8"))
    candidate_1814 = json.loads((AUDIT / "candidate_1_8_14_build.json").read_text(encoding="utf-8"))
    deploy_1814 = json.loads((AUDIT / "deploy_1_8_14_result.json").read_text(encoding="utf-8"))
    categories = [
        {"style_code": "bond_convertible", "label": "可转债", "selected": 59, "n": 204, "median_annual_3y_pct": 3.5594, "mdd_cap_pct": 13.91},
        {"style_code": "bond_credit", "label": "信用债", "selected": 28, "n": 95, "median_annual_3y_pct": 3.0743, "mdd_cap_pct": 1.838},
        {"style_code": "bond_index", "label": "指数债", "selected": 74, "n": 221, "median_annual_3y_pct": 2.6445, "mdd_cap_pct": 1.383},
        {"style_code": "bond_primary_enhanced", "label": "一级债基（增强）", "selected": 33, "n": 92, "median_annual_3y_pct": 2.7627, "mdd_cap_pct": 1.66},
        {"style_code": "bond_pure", "label": "纯债（综合）", "selected": 266, "n": 827, "median_annual_3y_pct": 2.8608, "mdd_cap_pct": 1.382},
        {"style_code": "bond_rate", "label": "利率债", "selected": 29, "n": 75, "median_annual_3y_pct": 3.1677, "mdd_cap_pct": 2.301},
        {"style_code": "bond_secondary_enhanced", "label": "二级债基（增强）", "selected": 115, "n": 324, "median_annual_3y_pct": 3.4732, "mdd_cap_pct": 6.635},
        {"style_code": "bond_short", "label": "中短债", "selected": 107, "n": 319, "median_annual_3y_pct": 2.173, "mdd_cap_pct": 0.579},
    ]
    frozen_summary = []
    for g in frozen.get("generations", []):
        frozen_summary.append({
            "generation": g.get("generation"), "nav_as_of": g.get("nav_as_of"),
            "counts": g.get("counts"), "new_style_counts": g.get("new_style_counts"),
            "old_formal_kept": g.get("old_formal_kept"),
            "old_formal_left_out": [x.get("fcode") for x in g.get("old_formal_left_out") or []],
            "new_selected_purchase_status": g.get("new_selected_purchase_status"),
            "new_selected_buyable_state": g.get("new_selected_buyable_state"),
        })
    holdout_summary = {
        "quarterly": holdout.get("quarterly_snapshots", {}).get("summary"),
        "frozen_publications": holdout.get("frozen_publication_snapshots", {}).get("summary"),
        "non_replayable_frozen": [
            {"as_of": r.get("as_of"), "generation": r.get("generation"), "reason": r.get("reason")}
            for r in holdout.get("frozen_publication_snapshots", {}).get("snapshots", [])
            if r.get("replayable") is False],
    }
    pit_summary = {
        "null_computed_at": pit.get("null_computed_at"),
        "events": {k: (pit.get("events") or {}).get(k) for k in (
            "n", "null_avail", "null_obs", "null_ann", "ann_present",
            "available_at_le_2026_12_21", "ex_before_but_avail_after")},
        "boundary_sample": (pit.get("events") or {}).get("boundary_sample"),
        "runs": [{"generation": r.get("generation"), "decision_at": r.get("decision_at"),
                  "strict_meta": r.get("strict_meta"), "period_compare": r.get("period_compare")}
                 for r in pit.get("runs", [])],
    }
    local_full = _local_full()
    prod_facts = {
        "stage": "6.40", "version": "1.8.14",
        "deployment_commit": DEPLOY, "image": IMAGE, "image_sha256": IMAGE_ID,
        "tag": TAG, "tag_peeled": DEPLOY, "release_url": RELEASE_URL,
        "release_prerelease": True,
        "baseline": {"version": "1.8.12", "image": BASELINE_IMAGE, "image_sha256": BASELINE_IMAGE_ID,
                     "deployment_commit": BASELINE_DEPLOY, "tag": "v1.8.12",
                     "note": "1.8.12 旧 run_id 历史快照徽章；1.8.13 历史持仓 repeated bond_code 聚合；1.8.8–1.8.12 镜像保留回滚"},
        "ci": {"run_id": CI_RUN, "head_sha": DEPLOY, "conclusion": "success",
               "artifact": "browser-artifacts", "artifact_bytes": CI_ART_BYTES,
               "artifact_digest": CI_ART_DIGEST,
               "note": "中间提交 23fe1c7 CI failure、6ef2005 cancelled；失败记录保留；1.8.10/1.8.11 各自 CI success"},
        "recovery_point": {
            "path": "backups/20261222T185004-pre-1.8.8/20261222T185005-pre-1.8.8",
            "point_id": "04bf943dde1c32b284cbcaae18345965", "bytes": 13103531075,
            "elapsed_s": 2703.6, "valid": True, "protected": True, "includes_raw": True,
            "generation_at_backup": 118,
        },
        "tests": {
            "local_full": local_full,
            "image_full": {"image": IMAGE,
                           "command": "docker run --rm -e TZ=Asia/Shanghai --entrypoint python -w /app fundana:1.8.14 -B -X utf8 -m unittest discover -s tests -t .",
                           "tests": 2271, "skipped": 13, "seconds": 290.28, "ok": True},
            "stage640": {"file": "tests/test_stage640.py", "tests": 15, "ok": True},
        },
        "production": {
            "generation": 120,
            "publication_id": "9cc7f33780c94fe8b3d6c6d234928125",
            "run_id": "20261222T200052-screen-3eedde",
            "context_id": "6383ec7ea2a24c40bc4a9563b19b0a5d",
            "business_date": "2026-12-21", "nav_as_of": "2026-12-21", "metric_as_of": "2026-12-21",
            "screen_contract": "screen-bond-v13-performance-2026.12.22",
            "strategy": "performance_v1",
            "evidence_level": "LEVEL_1_RESEARCH",
            "basis": "historical_performance_only",
            "predictive_validation": False,
            "counts": {"universe": 8748, "eligible_representatives": 2157,
                       "selected": 711, "categories": 8},
            "categories": categories,
            "boards": {"bond_stable": 711, "bond_enhanced": 0, "bond_core": 0,
                       "bond_core10": 0, "bond_long": 0, "bond_watch": 0,
                       "bond_locked": 0, "bond_rookie": 0},
            "selection_rule": "三年年化>0 且 >= 同类中位数 且 三年最大回撤 <= 本类冻结上限(2025-12-31 p75)",
            "representative_rule": "同基金仅保留一个非机构、费用证据可核验、持续费更低的代表份额（最后按代码），不按收益选份额",
            "excluded_reasons": {"performance_no_3y_metric": 3663, "performance_family_representative_only": 1893,
                                 "performance_not_open_end": 1341, "performance_annual_below_median": 1076,
                                 "performance_mdd_above_cap": 634, "performance_institution_share": 582,
                                 "performance_exchange_traded": 301, "performance_metric_end_mismatch": 148,
                                 "performance_metric_flags": 114, "performance_annual_non_positive": 32,
                                 "performance_window_incomplete": 9},
            "supersedes_generation": 119,
            "supersedes_publication_id": "00c05ec3783f4aee985c0695a2603b71",
            "supersedes_note": "Gen119 的三个累计收益字段误做了小数转百分点乘 100；Gen120 修正为百分比原值并向前替代，历史行不改写。",
            "UI": {"checks_passed": sum(1 for c in checks if c.get("pass")), "checks_total": len(checks),
                   "screenshots": len(list(UI.glob("*.png"))), "page_errors": 0},
            "verify_db": {"files_checked": 739, "ok": True},
            "gate": {"status": "warning", "blocks": [],
                     "warnings": ["validation_cross_source", "valuation_unavailable", "stale_publication",
                                  "board_drift", "dsr_skill"]},
            "historical_gen118": {"generation": 118, "publication_id": "135b8bb6cb7544fdb141cb08da561e41",
                                  "screen_contract": "screen-bond-v12.1-2026.12.15",
                                  "history_immutable": True},
            "daily_report": {"report_id": "20261222T200038-daily-19cdfc#r2",
                             "generated_at": "2026-12-22T21:02:01+08:00",
                             "daily_run_id": "20261222T200038-daily-19cdfc",
                             "screen_run_id": "20261222T200052-screen-3eedde",
                             "context_id": "6383ec7ea2a24c40bc4a9563b19b0a5d",
                             "changes": ["正式榜单 generation 118 → 120（净值日 2026-12-21 / 指标日 2026-12-21）",
                                         "正式榜单 gen 118→120 进出：进入 705 条、退出 8 条（债券基金表现榜 +705/-8）"]},
            "old_link": {"run_id": "20261222T073841-screen-3be3d1", "generation": 118,
                         "fcode": "003167", "board": "bond_enhanced", "board_label": "增强债榜",
                         "rank": 2, "passed": True,
                         "revisions_checked": [112, 115, 116, 118, 119, 120],
                         "revision_manifest_sha_ok": True,
                         "historical_badge": "1.8.12 页头显示「增强债榜 #2 + 历史快照」；当前 run 仍显示当前发布绑定"},
            "forward_cohort": {
                "cohort_id": "20261222T200052-screen-3eedde",
                "publication_id": "9cc7f33780c94fe8b3d6c6d234928125",
                "business_date": "2026-12-21", "is_revision": 1,
                "revision_of": "20261221T231329-screen-f4d4aa",
                "created_at": "2026-12-22T21:21:07+08:00",
                "members": {"formal": 711, "control_style": 1446, "control_risk": 2133,
                            "total": 4290},
                "source": "live", "observations": {},
                "note": "1.8.10 补齐表现规则控制组；同日修订 cohort 保留并可由 daily 继续评估，不计入独立成熟样本。",
            },
            "windows_restore": {
                "status": "fixed_and_verified",
                "result": "audit/2026-12-api-audit/stage640/windows_restore_check.json",
                "check": "synthetic backup with manual-2026-12-20T18:06:46+08:00.json; restore ok=true; reports_renamed 1; restored file manual-2026-12-20T18_06_46+08_00.json",
            },
        },
        "evidence": {
            "frozen_replay": {
                "script": "audit/2026-12-api-audit/stage640/replay_frozen_rule.py",
                "result": "audit/2026-12-api-audit/stage640/frozen_replay_result.json",
                "generations": frozen_summary,
                "gen118_matches_gen120_production": True,
                "gen118_match_note": "Gen118 冻结输入回放 711 只与 Gen120 生产名单逐只一致（差集为空）",
            },
            "holdout_forward": {
                "script": "audit/2026-12-api-audit/stage640/holdout_forward.py",
                "result": "audit/2026-12-api-audit/stage640/holdout_forward_result.json",
                "summary": holdout_summary,
                "conclusion": "季度 365 日新规则落后同类等权 0.776pp（回撤更低）；冻结发布 5/10/20 日新名单收益略低于旧正式榜、回撤更高，至 12-21 基本持平；不构成策略有效性证据",
            },
            "strict_pit": {
                "script": "audit/2026-12-api-audit/stage640/strict_pit_shadow.py",
                "result": "audit/2026-12-api-audit/stage640/strict_pit_shadow_result.json",
                "summary": pit_summary,
            },
            "revision_check": {
                "script": "audit/2026-12-api-audit/stage640/revision_check.py",
                "result": "audit/2026-12-api-audit/stage640/revision_check_result.json",
                "summary": {"checked": 6, "all_ok": True,
                            "generations": [112, 115, 116, 118, 119, 120]},
            },
            "pending_families": {
                "script": "audit/2026-12-api-audit/stage640/pending_families_evidence.py",
                "result": "audit/2026-12-api-audit/stage640/pending_families_evidence.json",
                "midyear_probe": pending_mid,
                "summary": {"families": pending_fam.get("families"),
                            "unknown_families": len(pending_fam.get("unknown_families") or []),
                            "representatives": [x.get("representative") for x in pending_fam.get("items", [])],
                            "note": pending_fam.get("note")},
            },
            "pit_field_shadow": {
                "script": "audit/2026-12-api-audit/stage640/pit_field_shadow.py",
                "result": "audit/2026-12-api-audit/stage640/pit_field_shadow_result.json",
                "summary": [{"generation": r.get("generation"), "nav_as_of": r.get("nav_as_of"),
                             "fields": {k: {kk: vv for kk, vv in v.items() if kk != "samples"}
                                        for k, v in (r.get("fields") or {}).items()}}
                            for r in pit_field.get("runs", [])],
            },
            "stress_replay": {
                "script": "audit/2026-12-api-audit/stage640/pressure_replay_stage640.py",
                "result": "audit/2026-12-api-audit/stage640/pressure_replay_stage640_result.json",
                "summary": {"funds": stress.get("funds"), "summary": stress.get("summary")},
            },
            "open_items": open_items,
            "windows_restore": windows,
            "pit_provenance": pit_prov,
            "holdings_period_consistency": holdings_period,
            "natural_2250_verification": {
                "run": natural2250.get("run"),
                "publication": natural2250.get("publication"),
                "publication_gate_status": (natural2250.get("publication_gate") or {}).get("status"),
                "publication_gate_blocks": (natural2250.get("publication_gate") or {}).get("blocks"),
                "publication_gate_warnings": (natural2250.get("publication_gate") or {}).get("warnings"),
                "screen_run": natural2250.get("screen_run"),
                "forward_stage": natural2250.get("forward_stage"),
                "forward_observations": natural2250.get("forward_observations"),
                "cohorts_recent": natural2250.get("cohorts_recent"),
                "scheduler_heartbeat": heartbeat,
                "calendar_2027_recheck": calendar_recheck,
                "followup_0730": natural2250.get("followup_0730"),
                "natural_count": natural2250.get("natural_count"),
                "backup_after_daily": natural2250.get("backup_after_daily"),
                "scheduler_log_evidence": natural2250.get("scheduler_log_evidence"),
                "external_blocked_rechecks_20261223": external_recheck,
                "selected_anomaly_audit_gen121": anomaly,
                "classification_audit_gen121": cls_audit,
                "style_fix_impact": style_impact,
                "style_fix_review_decision": style_decision,
                "candidate_1_8_14": candidate_1814,
                "deploy_1_8_14": deploy_1814,
                "files": ["natural_2250_verify.py", "natural_2250_verify_result.json",
                          "scheduler_heartbeat_after_2250.json", "calendar_2027_recheck.py",
                          "calendar_2027_recheck_result.json", "forward_gen120_evaluate_stdout.txt"],
            },
        },
        "ui": {"checks_file": "audit/ui/stage640/deployed/checks.json",
               "facts_file": "audit/ui/stage640/deployed/facts.json",
               "screenshots": sorted(p.name for p in UI.glob("*.png")),
               "csv": "audit/ui/stage640/deployed/performance-ranking.csv"},
        "pending": [
            "P1-B 样本外/前瞻（IC 95% CI 下界 >0、DSR ≥0.95）；当前仍是历史表现筛选，不宣称预测能力",
            "2027 交易日历：沪深交易所 2027 官方休市通知未发布；已按用户决定用国务院 2027 放假通知+周末休市规则推导（state=derived、usable=true，2027-01-04 起门禁可用）；官方通知自动复查已按用户 2026-12-23 指示取消；2028 仍 calendar_unknown_year 阻断",
            "自然调度 3/3 已达成（12-21/12-22/12-23；12-23 22:50 daily 自然成功发布 Gen122 nav 2026-12-23 714 只；下一窗口 2026-12-24 07:30）；1.8.14 已于 2026-12-24 00:02 部署（healthz 1.8.14/100 表、verify --db 742 文件 ok generation 122）；style-2026.12.3 历史保留，style-2026.12.4 将在下一 fuse run 生效",
            "12 个旧增强待核家族：补证调查完成，公开季报仅前五大债券/类别合计，2026 中报/2025 年报同样仅前五名债券（519188 验证），缺发行人级明细，全部维持 holdings_unknown",
            "严格 PIT 全库逐字段：历史表字段已比对，费率 observed_at 早于决策且 8,843/9,268 只受 src_jbgk_profile 决策前观察支持（0 差异）、余 425 只无 jbgk 观察；身份 full_name/company_name/estab_date 决策前观察 8,861/9,273 只、0 差异（412 只无观察）；无逐日版本表，profile/fund 多数 12-22 更新，identity_status（全库均 ok）/family_id 无时间戳 current_only；事件 announced_at 当前 47/16,977（Gen120 时点 8/16,877，新增仅对之后 cohort 可用）",
            "全期逐键修复已完成（50,878 键，含 97 键/827 重复行聚合，postcheck mismatched=0）；更早季度逐键 SHA 修复未重跑项已关闭",
            "分类器 style-2026.12.4（classify_benchmark 权重<50 回退 + 混合二级不被 benchmark credit/rate 覆盖）与 2027 推导日历已随 1.8.14 部署；离线影响全库 183 只（6 孤儿+177 当前基金，4 只边界副作用已评审接受）/Gen121 5 只；未改写 Gen121 publication",
        ],
    }
    _write_lf(DELIV / "production_facts_stage640.json",
              json.dumps(prod_facts, ensure_ascii=False, indent=2))
    src = {
        "stage": "6.40", "version": "1.8.14",
        "local_full": local_full,
        "image_full": prod_facts["tests"]["image_full"],
        "stage640_tests": prod_facts["tests"]["stage640"],
        "ui_acceptance": prod_facts["production"]["UI"],
        "verify_db": prod_facts["production"]["verify_db"],
        "ci": prod_facts["ci"], "recovery_point": prod_facts["recovery_point"],
        "counts": prod_facts["production"]["counts"],
        "forward_cohort": prod_facts["production"]["forward_cohort"],
        "frozen_replay": {"gen118_matches_gen120_production": True,
                          "selected_by_generation": {str(g["generation"]): g["counts"]["new_selected"]
                                                     for g in frozen_summary}},
        "holdout": {"quarterly_365_excess_vs_category_pp":
                    holdout_summary["quarterly"]["all"]["365"]["mean_excess_vs_category_pp"],
                    "frozen_to_latest_excess_vs_old_formal_pp":
                    holdout_summary["frozen_publications"]["to_latest"]["new_excess_vs_old_formal_pp"],
                    "non_replayable_frozen": holdout_summary["non_replayable_frozen"]},
        "strict_pit": {"null_computed_at": pit_summary["null_computed_at"],
                       "announced_present": pit_summary["events"]["ann_present"],
                       "gen118_120_mismatch": 0},
        "pending_families": {"families": pending_fam.get("families"),
                             "unknown": len(pending_fam.get("unknown_families") or [])},
        "stress_replay": {"funds": stress.get("funds"), "summary": stress.get("summary")},
        "windows_restore": windows,
        "pit_provenance": pit_prov,
        "holdings_period_consistency": holdings_period,
    }
    _write_lf(DELIV / "source_test_results.json",
              json.dumps(src, ensure_ascii=False, indent=2))

    shot_files = sorted(UI.glob("*.png")) + sorted(UI.glob("*.csv")) + [
        UI / "checks.json", UI / "screenshot_index.json", UI / "facts.json"]
    _zip(DELIV / "ui_screenshots_stage640_deployed.zip", [p for p in shot_files if p.is_file()], UI)

    changed = [x for x in _git("diff", "--name-only", f"{BASE}..{DEPLOY}").splitlines() if x.strip()]
    diff = _git("diff", BASE, DEPLOY)
    log = _git("log", "--oneline", f"{BASE}..{DEPLOY}")
    with zipfile.ZipFile(DELIV / "code_review_stage640.zip", "w",
                         compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("README.txt",
                    "Stage 6.40 code review package (1.8.13 closeout)\n"
                    f"source base: {BASE}\ndeployment commit: {DEPLOY}\n"
                    f"final image: {IMAGE} {IMAGE_ID}\n"
                    "Covers source diff and files read from final deployment git objects.\n"
                    "Also includes Stage 6.40 audit scripts/results (read-only evidence).\n"
                    "Docs/交付 may have later commits; this archive locks deployment code.\n")
        zf.writestr("commit_log.txt", log)
        zf.writestr("code_diff.patch", diff)
        for rel in changed:
            try:
                blob = subprocess.check_output([GIT, "-C", str(ROOT), "show", f"{DEPLOY}:{rel}"])
            except Exception:
                continue
            zf.writestr("files_at_deploy/" + rel, blob)
        for name in ("replay_frozen_rule.py", "frozen_replay_result.json",
                     "gen118_vs_gen120_check.json",
                     "holdout_forward.py", "holdout_forward_result.json",
                     "strict_pit_shadow.py", "strict_pit_shadow_result.json",
                     "revision_check.py", "revision_check_result.json",
                     "pending_families_evidence.py", "pending_families_evidence.json",
                     "pit_field_shadow.py", "pit_field_shadow_result.json",
                     "pit_provenance.py", "pit_provenance_result.json",
                     "holdings_period_consistency.py", "holdings_period_consistency.json",
                     "holdings_repair_dryrun_all.py", "holdings_repair_dryrun_all_result.json",
                     "holdings_repair_period_dryrun.py", "holdings_repair_period_dryrun_result.json",
                     "holdings_repair_all_actual.py", "holdings_repair_all_actual_result.json",
                     "holdings_repair_postcheck.py", "holdings_repair_postcheck_result.json",
                     "backup_holdings_tables.py", "backup_holdings_tables_extra.py",
                     "pressure_replay_stage640.py", "pressure_replay_stage640_result.json",
                     "open_items_evidence.json", "windows_restore_check.json",
                     "calendar_probe.py", "create_gen120_forward_cohort.py",
                     "local_test_189_summary.json", "local_test_1811_summary.json",
                     "local_test_1812_summary.json", "local_test_1813_summary.json",
                     "holdings_repair_duplicates_actual.py", "holdings_repair_duplicates_actual_result.json",
                     "capture_stage640.cjs", "generate_gen120_daily_report.py"):
            p = AUDIT / name
            if p.is_file():
                zf.write(p, "audit_evidence/" + name)

    entries = [
        ("audit_report.md", "Stage 6.40 综合审计、重构与补证报告"),
        ("findings_closure_matrix.md", "去分层单名单与补证闭环矩阵"),
        ("next_phase_plan.md", "Stage 6.41 下一步计划"),
        ("production_acceptance_log.md", "Gen120/Gen121/Gen122 生产验收、自然窗口、1.8.14 部署与补证日志"),
        ("production_facts_stage640.json", "Gen120/Gen121/Gen122、规则、测试、恢复点、CI、自然窗口与补证事实"),
        ("source_test_results.json", "测试、UI、CI 与回放/前瞻/PIT 摘要"),
        ("ui_screenshots_stage640_deployed.zip", "7 张 1440/390 截图 + checks/facts/index + CSV"),
        ("code_review_stage640.zip", "dc705e7..28f43ac 源码 diff、部署文件与补证脚本"),
    ]
    lines = ["# Stage 6.40 交付索引（1.8.14 收尾）", "",
             "- 版本：`1.8.14`；镜像 `fundana:1.8.14`（image `" + IMAGE_ID + "`，GIT_SHA `145a812`，tag `v1.8.14`）；基线 1.8.13/1.8.12/1.8.8 保留回滚",
             "- 正式榜单：**Gen122** `057b68b1f1e4476091873e6b4320359c`（run `20261223T231123-screen-9318ce`，context `bf0c9e0d34190c4f163f31c1f41f420f`，nav/metric 2026-12-23；单一表现榜 **714 只**，无候选分层）；Gen121 `ac35099f4010488eabd319e4cc6b5cfa`（714 只）保留为历史 publication",
             "- 迁移：无；schema 0083 / healthz 100 表；`verify --db` 742 文件 `ok=true`（generation 122）；api/scheduler healthy（1.8.14）",
             "- 自然调度：2026-12-23 22:50 窗口（run `20261223T225000-daily-3d3b1a`，trigger=auto、force=False）成功；门禁 blocks=[]（warning 4 项），发布 Gen122（nav 2026-12-23，714 只）；应披露净值日连续计数 **3/3**（12-21/12-22/12-23）；下一窗口 2026-12-24 07:30",
             "- forward：Gen120/Gen121/Gen122 cohort 各 8,628 条 not_ready / 0 matured；Gen122 cohort `20261223T231123-screen-9318ce`（members 4,299）由自然 daily 自动创建",
             "- 测试：镜像 **2,271 tests OK（skipped=13，290.280s）**；本地全量 " + (
                 "%s tests OK（skipped=%s，%ss）" % (local_full.get("tests"), local_full.get("skipped"), local_full.get("seconds"))
                 if local_full.get("ok") else "见 source_test_results.json") + "；`tests/test_stage640.py` 15 项 + `DerivedCalendar2027Test` 5 项",
             "- 验收：**21/21 checks**、7 张 1440/390 截图、0 pageerror（`audit/ui/stage640/deployed/`）",
             "- 日报：`20261222T200038-daily-19cdfc#r2` 绑定 Gen120，`债券基金表现榜 +705/-8`",
             "- Gen120 固定 cohort：`20261222T200052-screen-3eedde`，正式 711 + control_style 1,446 + control_risk 2,133 = 4,290（同日修订）",
             "- CI：run `" + str(CI_RUN) + "` success；tag `v1.8.14` peeled `145a812`；1.8.14 部署 2026-12-24 00:02（含 style-2026.12.4 + 2027 推导日历）",
             "", "## 文件清单", "", "| 文件 | 说明 | 字节 | sha256 |", "|---|---|---:|---|"]
    for name, desc in entries:
        p = DELIV / name
        lines.append("| `%s` | %s | %d | `%s` |" % (name, desc, p.stat().st_size, _sha(p)))
    lines += ["", "## 关键结论", "",
              "- 用户侧只有一张 **债券基金表现榜**：同一截止日三年复权年化 >0、达到同类中位数、三年最大回撤不超过本类冻结上限；同基金固定规则只留一个代表份额。",
              "- 旧候选分层、规模/费率/经理/持仓硬门、动态分位、公司配额、Top10/核心/增强/观察/待核等不再进入新发布的用户名单；历史 Gen118 及之前保持原样。",
              "- 当前数据（Gen122）：入选 **714**（可转债60 / 信用30 / 指数74 / 一级33 / 纯债266 / 利率28 / 二级116 / 中短债107）；Gen121/Gen120 基线 714/711 用于补证对照。",
              "- 自然窗口与 2027 日历：2026-12-23 22:50 自然窗口成功（daily 22:50→23:14，post-publish 23:14:46），publish_precheck ok、门禁 blocks=[]，Gen122 committed 714（nav 2026-12-23）；自然调度 3/3 达成；2027 使用国务院通知+周末规则推导日历（state=derived、usable=true，2027-01-04 起门禁可用；2028 仍阻断）；官方通知自动复查已取消。",
              "- 1.8.14 部署：2026-12-24 00:02 部署（style-2026.12.4 分类修复 + 2027 推导日历）；healthz 1.8.14/100 表、verify --db 742 文件 ok generation 122；Gen121 publication 与 style-2026.12.3 历史保留；style-2026.12.4 分类行将在下一 fuse run 生效。",
              "- Gen121 入选 714 异常复核：1095 指标缺失 0、年化全部 >0、primary/confirmed 714、unconfirmed 0、metric_flags 空、无同族/同代码重复；唯一 gap>30 为 000497 731 天（2014→2016，3 年窗外）。",
              "- 补证：Gen112/115/116/118 冻结回放 714/710/710/711，Gen118 与 Gen120 生产 711 逐只一致；时间留出对照未显示新规则跑赢同类等权或旧正式榜（季度 365 日 −0.776pp、冻结发布 5/10/20 日新−旧正式 −0.077/−0.130/−0.028pp，至 12-21 +0.006pp），不构成预测能力证据。",
              "- Gen120 日报绑定与单一榜单变更行、旧 `run_id` 深链 Gen118 增强榜 #2、旧 revision sha、严格 PIT 边界（`computed_at` 空 0；事件 `announced_at` 仅 8/16,877）均已留证。",
              "- 追加补证：Gen120 固定 forward cohort（711 正式 + 1,446 控制组 + 2,133 风险邻居）；12 家族逐家族证据（全部维持 unknown）；Gen116/118/120 字段级 PIT 影子；压力复投 31 只/89 窗口（2 只 ok→watch）；Windows restore 冒号文件端到端验证；Q1/Q2 当前 raw_missing=0。",
              "- 未完成保持：P1-B 成熟前瞻、12 家族发行人级明细、严格 PIT current-only 字段/事件公告可见时间、2028 交易日历。",
              "- 1.8.14：style-2026.12.4 分类修复 + 2027 推导日历；1.8.13：历史持仓重复 `bond_code` 聚合（97 键修复）；1.8.12 旧 run_id 深链历史快照徽章（UX-18 关闭）。",
              "", "详见 `audit_report.md`、`findings_closure_matrix.md`、`production_acceptance_log.md`、`next_phase_plan.md` 与 `production_facts_stage640.json`。"]
    _write_lf(DELIV / "README.md", "\n".join(lines) + "\n")
    print(json.dumps({"deliverables": [p.name for p in sorted(DELIV.iterdir())],
                      "local_full": local_full}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
