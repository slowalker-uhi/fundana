# -*- coding: utf-8 -*-
"""Stage 6.38 交付物构建：事实 JSON、截图包、代码审查包与 README 索引。

代码审查包只从最终 git 对象读取（部署提交 18e5ff4），不混入交付工作树后续改动。
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
GIT = r"C:\Users\nick\AppData\Local\GitHubDesktop\app-3.7.0\resources\app\git\cmd\git.exe"
DELIV = ROOT / "audit" / "deliverables" / "stage638"
UI = ROOT / "audit" / "ui" / "stage638" / "deployed"
AUDIT = ROOT / "audit" / "2026-12-api-audit" / "stage638"
BASE_COMMIT = "c87a82f"
DEPLOY_COMMIT = "18e5ff4c69511f6665245dd0413009bdc223d3e7"
IMAGE = "fundana:1.8.6"
IMAGE_SHA = "sha256:e1c839a11bb7cc0e7a0e6b4c611e1878947d7ee98c662464e707c3049f0a223b"
CI_RUN = 50715774546
CI_ARTIFACT_BYTES = 655704
CI_ARTIFACT_DIGEST = "sha256:a82c9222f904d5b15a01df2664492aac391285230ab9a4de6509fef34357ce93"


def _git(*args: str) -> str:
    return subprocess.check_output([GIT, "-C", str(ROOT), *args]).decode("utf-8", "replace")


def _parse_tests(log: Path) -> dict:
    if not log.is_file():
        return {"ok": False, "note": "log_missing"}
    data = log.read_bytes()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        text = data.decode("utf-16", "replace")
    else:
        text = data.decode("utf-8", "replace")
    m = re.search(r"Ran (\d+) tests in ([\d.]+)s", text)
    skipped = re.search(r"OK \(skipped=(\d+)\)", text)
    return {
        "tests": int(m.group(1)) if m else None,
        "seconds": float(m.group(2)) if m else None,
        "skipped": int(skipped.group(1)) if skipped else 0,
        "ok": bool(m and re.search(r"^OK", text, re.M)),
    }


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _zip_dir(zip_path: Path, files: list[Path], base: Path) -> None:
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            zf.write(f, str(f.relative_to(base)).replace("\\", "/"))


def main() -> None:
    DELIV.mkdir(parents=True, exist_ok=True)
    local = _parse_tests(ROOT / ".tmp" / "stage638_local_tests_final.log")
    image = _parse_tests(ROOT / ".tmp" / "stage638_image_tests_final.log")
    local_txt = ("**%s tests OK（skipped=%s，%ss）**" %
                 (local.get("tests"), local.get("skipped"), local.get("seconds"))
                 if local.get("ok") else "待最终运行")
    image_txt = ("**%s tests OK（skipped=%s，%ss）**" %
                 (image.get("tests"), image.get("skipped"), image.get("seconds"))
                 if image.get("ok") else "待最终运行")
    for name in ("audit_report.md", "production_acceptance_log.md"):
        p = DELIV / name
        if p.is_file():
            t = p.read_text(encoding="utf-8")
            t = t.replace("__LOCAL_FULL__", local_txt).replace("__IMAGE_FULL__", image_txt)
            p.write_text(t, encoding="utf-8")

    checks = json.loads((UI / "checks.json").read_text(encoding="utf-8"))
    facts = json.loads((UI / "facts.json").read_text(encoding="utf-8"))
    base_replay = json.loads((AUDIT / "baseline_replay_result.json").read_text(encoding="utf-8"))
    dyn_replay = json.loads((AUDIT / "dynamic_replay_result.json").read_text(encoding="utf-8"))
    pressure = json.loads((AUDIT / "pressure_replay_result.json").read_text(encoding="utf-8"))
    prod_facts = {
        "stage": "6.38", "version": "1.8.6",
        "deployment_commit": DEPLOY_COMMIT, "image": IMAGE, "image_sha256": IMAGE_SHA,
        "tag": "v1.8.6", "tag_peeled": DEPLOY_COMMIT,
        "release_url": "https://github.com/slowalker-uhi/fundana/releases/tag/v1.8.6",
        "release_prerelease": True,
        "remote_main": "18e5ff4c69511f6665245dd0413009bdc223d3e7",
        "ci": {"run_id": CI_RUN, "head_sha": DEPLOY_COMMIT, "conclusion": "success",
               "artifact": "browser-artifacts", "artifact_bytes": CI_ARTIFACT_BYTES,
               "artifact_digest": CI_ARTIFACT_DIGEST},
        "tests": {
            "local_full": {"command": "python -m unittest discover -s tests -t .", **local},
            "image_full": {"command": "docker run --rm -e TZ=Asia/Shanghai --entrypoint python -w /app fundana:1.8.6 -B -X utf8 -m unittest discover -s tests -t .", **image},
            "stage638": {"file": "tests/test_stage638.py", "tests": 15, "ok": True},
        },
        "publication": {
            "generation": 116,
            "publication_id": "fa59b529443947e28d271e803f12b2cf",
            "run_id": "20261221T073840-screen-16f92e",
            "context_id": "ac1ab4b40a477a04e13d1216fb1bbed9",
            "nav_as_of": "2026-12-18", "metric_as_of": "2026-12-18",
            "unchanged_in_this_round": True,
            "boards": {"bond_stable": 12, "bond_enhanced": 2, "bond_core": 3,
                       "bond_core10": 1, "bond_long": 1, "bond_watch": 88,
                       "bond_locked": 9, "bond_rookie": 30},
        },
        "layers": {
            "enhanced": {"counts": (facts.get("enhanced") or {}).get("counts"),
                         "funnel": (facts.get("enhanced") or {}).get("funnel")},
            "stable": {"counts": (facts.get("stable") or {}).get("counts"),
                       "funnel": (facts.get("stable") or {}).get("funnel")},
        },
        "review": {
            "enhanced_total": (facts.get("review_enhanced") or {}).get("total"),
            "enhanced_credit_issuer": (facts.get("review_enhanced_credit") or {}).get("total"),
            "enhanced_credit_before_reason": (facts.get("review_enhanced_credit") or {}).get("total_before_reason"),
            "enhanced_credit_by_constraint": (facts.get("review_enhanced_credit") or {}).get("by_constraint"),
            "decision_006207_run_id": (facts.get("decision_006207") or {}).get("run_id"),
        },
        "dynamic_research": {
            "research_only": True, "strategy": "enhanced_dynamic_v1",
            "counts": (facts.get("dynamic") or {}).get("counts"),
            "styles": {k: {kk: v.get(kk) for kk in ("status", "shares", "families",
                                                    "effective_families", "threshold",
                                                    "median_net_return_pct", "passed_shares",
                                                    "passed_families")}
                       for k, v in ((facts.get("dynamic") or {}).get("styles") or {}).items()},
            "research_candidates": [r.get("fcode") for r in
                                    (next((g for g in dyn_replay.get("generations", [])
                                           if g.get("generation") == 116), {})
                                     .get("share_rows") or [])
                                    if r.get("stage") == "research_candidate"],
        },
        "acceptance": {
            "script": "audit/2026-12-api-audit/stage638/capture_stage638.cjs",
            "generation": 116, "checks": len(checks),
            "passed": sum(1 for c in checks if c.get("pass")),
            "failed": sum(1 for c in checks if not c.get("pass")),
            "screenshots": 14, "page_errors": 0,
            "output_dir": "audit/ui/stage638/deployed",
        },
        "baseline_replay": {
            "summary": base_replay.get("summary"),
            "generations": [{"generation": g.get("generation"),
                             "enhanced": {k: g.get("enhanced", {}).get(k) for k in
                                          ("mother_shares", "old_pass_shares", "new_pass_shares",
                                           "frozen_pass_shares", "no_overlay_diag_shares",
                                           "no_overlay_diag_families")},
                             "stable": {k: g.get("stable", {}).get(k) for k in
                                        ("mother_shares", "old_pass_shares", "new_pass_shares",
                                         "frozen_pass_shares")},
                             "quality_l2_l3": g.get("quality_l2_l3", {}).get("rows")}
                            for g in base_replay.get("generations", [])],
        },
        "dynamic_replay": {
            "validation": dyn_replay.get("validation"),
            "generations": [{"generation": g.get("generation"), "counts": g.get("counts"),
                             "new_stage_counts": g.get("new_stage_counts")}
                            for g in dyn_replay.get("generations", [])],
        },
        "pressure_replay": {
            "funds": pressure.get("funds"), "summary": pressure.get("summary"),
            "note": pressure.get("note"),
        },
        "verify_db": {"generation": 116, "files_checked": 170, "ok": True},
        "backup": {
            "new_protected_created": False,
            "reason": "no production data writes in this round (no migration/rescreen/publish)",
            "existing_daily_gen116": {"path": "backups/20261221T074025-daily", "valid": True,
                                      "includes_raw": True, "protected": False,
                                      "total_bytes": 12732635564, "generation": 116},
            "existing_protected_gen114": {"path": "backups/20261220T163758-pre-1.8.5",
                                          "valid": True, "protected": True,
                                          "includes_raw": True, "generation": 114},
        },
        "pending": [
            "P1-B out-of-sample/forward validation; formal switch stays RESEARCH_ONLY",
            "12 enhanced pending families issuer/top10 evidence",
            "strict PIT per-field shadow validation",
            "pressure reinvestment extended shadow validation",
            "2027 official trading calendar",
            "natural scheduler 3/3 disclosure days (0/3; next window 2026-12-21 22:50)",
            "Windows backup.restore reports colon filename",
            "Q1/Q2 raw_missing=10 and earlier-quarter inspection",
        ],
    }
    (DELIV / "production_facts_stage638.json").write_text(
        json.dumps(prod_facts, ensure_ascii=False, indent=2), encoding="utf-8")

    # 截图包：只读生产验收产物（截图 + checks + index + 2 个导出 CSV + 精简 facts）
    shot_files = sorted(UI.glob("*.png")) + sorted(UI.glob("*.csv")) + [
        UI / "checks.json", UI / "screenshot_index.json", UI / "facts.json"]
    shot_zip = DELIV / "ui_screenshots_stage638_deployed.zip"
    _zip_dir(shot_zip, [p for p in shot_files if p.is_file()], UI)

    # 代码审查包：最终 git 对象（部署提交 18e5ff4）
    review_zip = DELIV / "code_review_stage638.zip"
    paths = ["CHANGELOG.md", "README.md", "config/app.yaml", "deploy/docker/Dockerfile",
             "fundana/__init__.py", "fundana/api/board_layers.py", "fundana/api/csv_export.py",
             "fundana/api/decision.py", "fundana/api/server.py", "fundana/board_catalog.py",
             "fundana/screen/engine.py", "fundana/screen/holdings_review.py",
             "fundana/screen/dynamic_enhanced.py", "web/app.js", "web/styles.css",
             "tests/test_stage638.py", "audit/2026-12-api-audit/stage638/baseline_replay.py",
             "audit/2026-12-api-audit/stage638/dynamic_replay.py",
             "audit/2026-12-api-audit/stage638/pressure_replay.py",
             "audit/2026-12-api-audit/stage638/capture_stage638.cjs"]
    diff = _git("diff", BASE_COMMIT, DEPLOY_COMMIT, "--", *paths)
    log = _git("log", "--oneline", f"{BASE_COMMIT}..{DEPLOY_COMMIT}")
    with zipfile.ZipFile(review_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("README.txt",
                    "Stage 6.38 code review package\n"
                    f"base commit: {BASE_COMMIT}\n"
                    f"deployment commit: {DEPLOY_COMMIT}\n"
                    "Scope: code/test/config/acceptance script diff from final git objects;\n"
                    "generated from git diff/log, not from delivery working tree.\n")
        zf.writestr("commit_log.txt", log)
        zf.writestr("code_diff.patch", diff)
        for rel in paths:
            if rel.startswith("audit/2026-12-api-audit/"):
                continue
            try:
                blob = subprocess.check_output([GIT, "-C", str(ROOT), "show",
                                                f"{DEPLOY_COMMIT}:{rel}"])
            except subprocess.CalledProcessError:
                continue
            zf.writestr("files_at_deploy/" + rel, blob)
        for rel in ("audit/2026-12-api-audit/stage638/capture_stage638.cjs",
                    "audit/2026-12-api-audit/stage638/baseline_replay.py",
                    "audit/2026-12-api-audit/stage638/dynamic_replay.py",
                    "audit/2026-12-api-audit/stage638/pressure_replay.py"):
            blob = subprocess.check_output([GIT, "-C", str(ROOT), "show",
                                            f"{DEPLOY_COMMIT}:{rel}"])
            zf.writestr("scripts_at_deploy/" + rel.split("/")[-1], blob)

    entries = [
        ("audit_report.md", "Stage 6.38 审计报告"),
        ("findings_closure_matrix.md", "闭环矩阵"),
        ("next_phase_plan.md", "Stage 6.39 下一步计划"),
        ("production_acceptance_log.md", "生产验收日志"),
        ("production_facts_stage638.json", "Gen116/八榜/动态研究/验收/CI/回放事实"),
        ("source_test_results.json", "本地/镜像测试、UI 验收、CI、verify 与回放摘要"),
        ("ui_screenshots_stage638_deployed.zip", "14 张 1440/390 截图 + checks/facts/index + 导出 CSV"),
        ("code_review_stage638.zip", "c87a82f..18e5ff4 代码 diff + 部署提交文件（最终 git 对象）"),
    ]
    # source_test_results.json
    src = {
        "stage": "6.38", "version": "1.8.6", "deployment_commit": DEPLOY_COMMIT,
        "image": IMAGE, "image_sha256": IMAGE_SHA,
        "local_full": local, "image_full": image,
        "stage638_tests": {"file": "tests/test_stage638.py", "tests": 15, "ok": True},
        "production_verify_db": prod_facts["verify_db"],
        "ui_acceptance": prod_facts["acceptance"],
        "ci": prod_facts["ci"],
        "baseline_replay": prod_facts["baseline_replay"],
        "dynamic_replay": {"validation": prod_facts["dynamic_replay"]["validation"],
                           "gen116_counts": next((g["counts"] for g in dyn_replay.get("generations", [])
                                                  if g.get("generation") == 116), None)},
        "pressure_replay": prod_facts["pressure_replay"],
        "backup": prod_facts["backup"],
    }
    (DELIV / "source_test_results.json").write_text(
        json.dumps(src, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = ["# Stage 6.38 交付索引（1.8.6）", "",
             "- 版本：`1.8.6`；镜像 `fundana:1.8.6`（image `" + IMAGE_SHA + "`，GIT_SHA `18e5ff4`，tag `v1.8.6`）",
             "- 正式榜单：**Gen116** `fa59b529443947e28d271e803f12b2cf`（run `20261221T073840-screen-16f92e`，context `ac1ab4b40a477a04e13d1216fb1bbed9`，nav/metric 2026-12-18；八榜 12/2/3/1/1/88/9/30；本轮未改 publication/screen_decision/日报）",
             "- 迁移：无；schema 0083 / healthz 100 表；api/scheduler healthy；`verify --db` 170 文件 `ok=true`",
             "- 测试：本地 " + local_txt + "；镜像内 " + image_txt + "；`tests/test_stage638.py` 15 项",
             "- 验收：**36/36 checks**、14 张 1440/390 截图、0 pageerror（`audit/ui/stage638/deployed/`）",
             "- CI：run `50715774546` success；artifact `browser-artifacts` 655,704 字节 `sha256:a82c9222…`",
             "", "## 文件清单", "",
             "| 文件 | 说明 | 字节 | sha256 |", "|---|---|---:|---|"]
    for name, desc in entries:
        p = DELIV / name
        lines.append("| `%s` | %s | %d | `%s` |" % (name, desc, p.stat().st_size, _sha(p)))
    lines += ["", "## 关键结论", "",
              "- **动态业绩门研究**：同风格 50/30/20 单一综合分 + 有效家族代表中位动态线；Gen116 动态过线 428 份额 / 229 家族 / 6 研究候选（含现有正式 2 只 + 旧准入未过 4 只），**RESEARCH_ONLY，不是正式增量**。",
              "- **等价清理**：Gen112/115/116 冻结输入回放旧/新差异 0；Gen116 增强 894→26→18→2、仅去严格叠加诊断 55/41；稳健旧/新一致。",
              "- **候选对比**：增强默认 18 份额 / 14 家族（正式 2 + 待核 12）；单项「单一信用发行人集中度」命中 15 份额；49 条近门槛单列；证据/对比/导出/分页与 390 首屏候选行通过。",
              "- **分榜视角**：核心/长期筛选视角（3/1）、收益精选组合工具（1，暂无满足约束的分散组合）、观察 7 超限/78 待核、受限 9 待核、新锐 30 无结论。",
              "- **未完成**：P1-B 样本外/前瞻（IC/DSR）、12 个待核家族补证、严格 PIT 逐字段、2027 日历、自然调度 3/3、Windows 恢复冒号文件名；本轮无数据写入未新建 PROTECTED 恢复点。",
              "", "详见 `audit_report.md`、`findings_closure_matrix.md`、`production_acceptance_log.md`、`next_phase_plan.md` 与 `production_facts_stage638.json`。"]
    (DELIV / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"local": local, "image": image,
                      "deliverables": [p.name for p in sorted(DELIV.iterdir())]},
                     ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
