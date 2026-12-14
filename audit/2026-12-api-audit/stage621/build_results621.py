# -*- coding: utf-8 -*-
"""Stage 6.21 结果段生成器：把本轮实测数字写进 source_test_results.json。

所有数字来自本轮实际探针输出（audit/2026-12-api-audit/stage621/）与生产只读查询，
不做任何推算填充。生成后顶层 stage 一并更新为 6.21（修正 §11.1 指出的陈旧 current）。
"""
import json, pathlib

ROOT = pathlib.Path(__file__).resolve().parents[3]
TARGET = ROOT / "audit" / "reports" / "source_test_results.json"

seg = {
    "stage": "6.21",
    "generated_at": "2026-12-14T17:40:00+08:00",
    "scope": "经济收益修复(F-148/F-149)、指标身份(D-146)、快照不可变(D-152/D-153)、"
             "raw 分位(D-147)、份额族(D-150)、费用档(D-151)、持仓门复核(F-110)、"
             "PC 自选工作台(D-154)、CLOUD_FIRST 交付(CI/镜像/部署)",
    "environment": {
        "business_date": "2026-12-14",
        "nav_as_of": "2026-12-11",
        "universe_size": 8752,
        "published_publication": "414f6da355584fa7be935d61eb20e5ff",
        "published_generation": 102,
        "schema_migrations": 80,
        "tables": 96,
        "code_version": "1.0.33",
    },
    "tests": {
        "local_host": {"ran": 2112, "skipped": 12, "result": "OK", "elapsed_s": 292.5,
                       "command": "python -m unittest discover -s tests -t ."},
        "stage621_new": {
            "test_stage621_economic": 18,
            "test_stage621_percentile": 10,
            "test_stage621_events": 6,
            "test_stage621_watchlist": 9,
            "test_screen_split_class": 1,
        },
        "ci_run": 49242325897,
        "ci_jobs": ["backend", "frontend-static-verified", "browser", "image", "image-verify"],
        "ci_conclusion": "success",
    },
    "economic_event_reconciliation": {
        "formula_contract": "fundana-risk-2026.12.2",
        "classification_rules": [
            "event -> USE_EVENT",
            "|ratio-1|<=0.05 -> NORMAL",
            "is_scale_factor 且 |growth|<=0.10 -> ZERO_SPLIT/scale_factor_flat",
            "|level|>0.50 且 gap<=30d -> DROP/extreme_level_shift_no_event",
            "clean 因子: growth 空或≈0 -> ZERO_SPLIT；growth 与跌幅同幅 -> ZERO_SPLIT(未复权)；否则 CONFLICT",
            "非标准因子: growth 一致 -> USE_GROWTH；growth 空或≈0 -> DROP（不再用 level 反推）",
        ],
        "recompute": {"funds": 8895, "archived": 80055, "recomputed": 8895, "failed": 0},
        "fund_metric_after": {
            "rows": 80055,
            "return_evidence": {"confirmed": 57560, "no_series": 22413, "unconfirmed": 82},
            "calc_sha_null": 0,
        },
        "nav_step_evidence": {"rows": 1629,
                              "by_decision": {"use_growth": 1529, "drop_unconfirmed": 90,
                                              "zero_split": 10}},
        "impact_vs_12_1": {"funds": 263, "period_rows_lost": 20, "gained": 15, "changed": 454,
                           "lost_funds": ["002924", "012623", "013835", "016295", "019568",
                                          "019569", "020069", "020070", "022990"]},
        "case_013835": {"date": "2026-10-09", "unit_prev": 1.004, "unit_cur": 3.2275,
                        "growth_pct": 221.46, "decision": "DROP/extreme_level_shift_no_event",
                        "note": "纯债基金单日 3.2146 倍，无事件记录；不得进正式收益链"},
        "case_002924": {"note": "growth 恒 0 但 unit 变动 -> 旧实现记 0 收益；新规则按未证实隔离"},
        "f149_event_gate": {
            "corporate_actions": 15567,
            "by_status": {"VENDOR_CONSISTENT": 1003, "CONFLICT": 5, "DERIVED_SERIES": 14516},
            "derived_rejected_ratio_scale": {"rows": 14236, "funds": 53, "pct": 98.4},
            "note": "unit/acc 报价单位错位（比值越界）的派生分红一律不采信；VENDOR 系不受影响",
        },
    },
    "metric_identity": {
        "impl_files": ["contract.py", "evidence.py", "window.py", "risk.py", "totalreturn.py"],
        "calc_sha": "sha256(impl_sha|contract|caps|rf|mar|trading_days|period|basis|n_obs|dates|events)",
        "d146_recheck": {
            "snapshot_rows": 1547,
            "diff_rows": 77,
            "reproduce_with_current_inputs": "77/77 逐字段一致 (1e-12)",
            "acc_equals_unit_variant_matches": "46/77 全字段",
            "root_cause": "快照后 2026-12-14T09:08-09:10 有一次整体重算，写回可变聚合 fund_metric；"
                          "冻结值本身可用当前实现+当前输入精确复现，不是算式漂移",
            "previous_claim": "72 行来自算式实现变化 —— 已纠正",
        },
    },
    "snapshot_integrity": {
        "publication_metric_snapshot_rows": 1547,
        "written_at_non_null": 1547,
        "new_columns": ["written_at", "source_computed_at", "source_row_id", "content_sha", "calc_sha"],
        "immutability": {"inserted": 0, "unchanged": 1547, "conflict": 0},
        "publication_metric_assessment_rows": 0,
        "behaviour": "内容相同 -> unchanged；内容不同 -> 保留 live 行并写 assessment(content_mismatch)，不覆盖",
    },
    "ratio_percentile_audit": {
        "screen_contract": "screen-bond-v12-2026.12.14",
        "ratio_basis": "raw",
        "hysteresis_rel": {"sharpe_min": 0.02, "sortino_min": 0.02, "calmar_min": 0.02},
        "displacement_percentile_rank": {
            "sortino": {"mean": 2.4508, "p90": 12.1204, "max": 22.1329, "gt5pt": 1236,
                        "spearman": 0.9894, "cap_hits": 1597},
            "calmar": {"mean": 0.284, "p90": 0.0, "max": 7.5302, "gt5pt": 183,
                       "spearman": 0.9996, "cap_hits": 544},
            "sharpe": {"mean": 0.0127, "p90": 0.0, "max": 1.1529, "gt5pt": 0,
                       "spearman": 1.0, "cap_hits": 167},
            "note": "top10 交集恒为 10（百分位是单调变换），该字段无信息量，已从报告结论中移除",
        },
        "pit_gap_fixed": "metrics/pit.py 增加 RATIO_EVIDENCE_COLUMNS；fund_metric_daily 经 0079 加 raw_* 列",
        "raw_fallback": "raw 为空时回落截断列并在 thresholds 输出 raw_fallback_rows 计数（过渡期）",
    },
    "share_identity": {
        "funds": 9219,
        "families_before": 5079, "families_after": 5026,
        "multi_member_before": 3065, "multi_member_after": 3075,
        "changed_funds": 54,
        "defects": {"base_has_slash": [41, 0], "base_has_backend": [32, 0],
                    "base_ends_letter_run": [1, 1]},
        "note": "A/B、A/、(后端) 三类后缀归一；剩余 1 条 base_ends_letter_run 待人工核",
    },
    "fee_term_applicability": {
        "fund_fee_tier_rows": {"purchase": 20459, "redemption": 20031, "subscription": 17647},
        "redemption_band_null": {"lo": 8929, "hi": 9158, "funds_with_null_lo": 8485},
        "band_known_rule": "双边皆 NULL -> band_known=False（区间未知，不得当作覆盖全部天数）",
        "case_002603": {"before": "持 1000 天仍按 1.5%", "after": "redemption_band_unknown:N，不猜档位"},
    },
    "holdings_evidence": {
        "run": "20261214T170125-screen-cd02fc",
        "formal_candidates": 2,
        "baseline_gen102_formal": 161,
        "layer_L8H": 155,
        "reasons": {"holdings:scope_top5": 94, "holdings:insufficient_identity": 80,
                    "holdings:scope_partial_deep": 37, "holdings:scope_top10": 21,
                    "holdings:no_holdings": 2},
        "scope_distribution": {"top5": 94, "top10": 21, "partial_deep": 37, "full": 1, "none": 2},
        "coverage_pct": {"n": 153, "min": 8.276, "p50": 30.2307, "max": 95.4926},
        "counterfactual_if_scope_not_blocking": {"recovered": 72, "still_blocked_by_identity": 83},
        "note": "季报只披露前五/前十，覆盖率中位数 30.2%，SCOPE_FULL 结构性不可达；"
                "gen102 生成于 1.0.29，早于 d73ed08 引入的持仓门，所以此前未暴露",
    },
    "screening_replay": {
        "runs": {"gen102": "20261212T225733-screen-d8fcf4", "stage621": "20261214T170125-screen-cd02fc",
                 "capped_counterfactual": "20261214T170634-screen-bf8b66"},
        "boards": {"gen102": {"stable": 36, "core": 42, "enhanced": 12, "core10": 10,
                              "long": 20, "watch": 105, "locked": 13, "rookie": 30},
                   "stage621": {"stable": 2, "watch": 104, "locked": 13, "rookie": 30}},
        "capped_counterfactual_identical": True,
        "batch_reuse_rejected": "batch_screen_contract_mismatch: frozen=screen-bond-v11-2026.12.7 "
                                "current=screen-bond-v12-2026.12.14",
        "publish_blocked": "2026-12-14 17:07 daily --source manual --skip-publish 被 "
                           "snapshot_guard: unverified_snapshot_label 拦下（showday 12-14 / nav 12-11）",
        "verdict": "持仓证据门按当前严格度把正式榜压到 2 只；不得以此状态发布 gen103",
    },
    "desktop_ui": {
        "pack": "audit/ui/stage621/deployed/ui_screenshots_stage621_deployed.zip",
        "zip_sha256": "523580fc0d1e763cadf297b1921d2fd2356896f94a413a619a74f818b192a972",
        "zip_bytes": 1152521,
        "shots": 10,
        "assertions": "10/10 all_pass（含 a8b 自选工作台分组/排序/导出、a9 CSV 36 行标准解析）",
        "captured_from": "http://127.0.0.1:8091（生产容器 fundana:1.0.33，只读 GET）",
    },
    "deploy": {
        "image": "fundana:1.0.33",
        "image_id": "sha256:60d61e42add3ecf2a030afbd7e42fb83b3fa541b5b459d4637aa4fb78b23ac95",
        "git_sha": "e6e0728",
        "migrations_applied": ["0078_economic_evidence.sql", "0079_fund_metric_daily_ratios.sql",
                               "0080_watchlist_group.sql"],
        "tables": 96,
        "healthz": {"ok": True, "status": "ok", "code_version": "1.0.33"},
        "backup_before": {"path": "backups/20261214T161637-pre-1.0.33", "bytes": 9492194846,
                          "valid": True, "quick_check": "ok", "protected": True,
                          "recovery_point": "79642a1373e7551bbb2329aaa2ffeb07"},
        "scheduler": "停机（持仓门未校准前不发布）",
    },
    "ci_delivery": {
        "workflow": ".github/workflows/ci.yml",
        "run": 49242325897,
        "trigger": "workflow_dispatch build_image=true + push",
        "jobs": {"frontend-static-verified": "success", "backend": "success",
                 "browser": "success", "image": "success", "image-verify": "success"},
        "artifact": {"name": "fundana-image", "size_bytes": 54861668,
                     "image_id": "sha256:60d61e42add3ecf2a030afbd7e42fb83b3fa541b5b459d4637aa4fb78b23ac95"},
        "note": "image-verify 只做版本/健康检查，不等于同镜像完整回归；同镜像全量回归仍在本地执行",
    },
    "github_delivery": {"repo": "https://github.com/slowalker-uhi/fundana.git", "branch": "main",
                        "head_before_docs": "e6e0728"},
    "backup_safety": {"protected_packages": 1, "invalid_packages": 0,
                      "policy": "重大变更前 PROTECTED 状态包；失败包标无效且不占保留位"},
    "resource_cleanup": {"host_c_free_gb": 348, "backups_dir_gb": 163,
                         "note": "本轮只增 1 个 pre-1.0.33 包；临时容器已 --rm 退出"},
    "verdicts": {
        "git": "PUSHED",
        "production": "DEPLOYED",
        "date_integrity": "PASS",
        "metric_integrity": "PARTIAL",
        "backup_restore": "PASS",
        "source_pilot": "PARTIAL",
        "resource_governance": "PASS",
        "natural_window": "PENDING 0/3",
        "screening": "BLOCKED_BY_HOLDINGS_GATE",
    },
    "open_findings": ["F-156 持仓证据门把正式榜压到 2 只（scope 结构性不可达 full）",
                      "F-157 费用档双边 NULL 仍无法区分未披露与全区间（band_known 已标注）",
                      "F-158 份额族剩余 1 条 base_ends_letter_run",
                      "F-159 fund_metric_daily 12.1 旧行 raw_* 全 NULL（PIT 双契约并存）"],
    "decision_register": {
        "D-146": "APPROVED/IMPLEMENTED（calc_sha + 冻结引用，快照不可变）",
        "D-147": "APPROVED/IMPLEMENTED（raw 口径 + 2% 滞回；fund_metric_daily 0079 加列）",
        "D-148": "APPROVED/IMPLEMENTED（五类证据 + DROP 隔离；契约 2026.12.2）",
        "D-149": "APPROVED/PARTIAL（缩放派生分红闸 14,236 行；公告级分母仍 0）",
        "D-150": "CONDITIONAL_APPROVED/IMPLEMENTED（后缀归一；未做影子切换）",
        "D-151": "APPROVED/PARTIAL（band_known；条款生效日回填未做）",
        "D-152": "APPROVED/IMPLEMENTED（只插入 + assessment）",
        "D-153": "APPROVED/IMPLEMENTED（content_sha/calc_sha/return_evidence 入快照）",
        "D-154": "APPROVED/IMPLEMENTED（分组/排序/导出，fixture 9 项）",
        "D-155": "APPROVED/PENDING（自然窗口 0/3，无 force）",
        "D-156": "APPROVED/IN_PROGRESS（五报告原地维护）",
        "D-157": "PROPOSED（持仓证据双层：formal 需 full；limited 层可展示但需用户裁决）",
    },
}

data = json.loads(TARGET.read_text(encoding="utf-8"))
data["stage"] = "6.21"
data["generated_at"] = seg["generated_at"]
data["environment"] = seg["environment"]
data["stage621"] = seg
TARGET.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
print("keys", len(data), "bytes", TARGET.stat().st_size)
