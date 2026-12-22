# -*- coding: utf-8 -*-
"""Stage 6.39 交付物构建：事实 JSON、截图包、代码审查包与 README 索引。"""
from __future__ import annotations

import hashlib
import json
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
GIT = r"C:\Users\nick\AppData\Local\GitHubDesktop\app-3.7.0\resources\app\git\cmd\git.exe"
DELIV = ROOT / "audit" / "deliverables" / "stage639"
UI = ROOT / "audit" / "ui" / "stage639" / "deployed"
AUDIT = ROOT / "audit" / "2026-12-api-audit" / "stage639"
BASE = "86905c6"
DEPLOY = "51d462fc168f981b19dcedad888c77ab3bc771c0"
IMAGE = "fundana:1.8.7"
IMAGE_SHA = "sha256:8b23d1c6dd52b81f92a0d4358e046bf6aadbc472bd719a7945a53867e49b83a3"
CI_RUN = 50940578887
ART_BYTES = 655502
ART_DIGEST = "sha256:3ccde23a99d277b72be27c874d265a9ef9cf40fd1185f8919ae668097ec45c9d"


def _git(*args: str) -> str:
    return subprocess.check_output([GIT, "-C", str(ROOT), *args]).decode("utf-8", "replace")


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _zip(zip_path: Path, files: list[Path], base: Path) -> None:
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for f in files:
            zf.write(f, str(f.relative_to(base)).replace("\\", "/"))


def main() -> None:
    DELIV.mkdir(parents=True, exist_ok=True)
    checks = json.loads((UI / "checks.json").read_text(encoding="utf-8"))
    facts = json.loads((UI / "facts.json").read_text(encoding="utf-8"))
    replay = json.loads((AUDIT / "dynamic_replay_v2_result.json").read_text(encoding="utf-8"))
    prod_facts = {
        "stage": "6.39", "version": "1.8.7",
        "deployment_commit": DEPLOY, "image": IMAGE, "image_sha256": IMAGE_SHA,
        "tag": "v1.8.7", "tag_peeled": DEPLOY,
        "release_url": "https://github.com/slowalker-uhi/fundana/releases/tag/v1.8.7",
        "release_prerelease": True,
        "ci": {"run_id": CI_RUN, "head_sha": DEPLOY, "conclusion": "success",
               "artifact": "browser-artifacts", "artifact_bytes": ART_BYTES,
               "artifact_digest": ART_DIGEST},
        "tests": {
            "local_full": {"command": "python -m unittest discover -s tests -t .",
                           "tests": 2278, "skipped": 13, "seconds": 322.273, "ok": True},
            "image_full": {"command": "docker run --rm -e TZ=Asia/Shanghai --entrypoint python -w /app fundana:1.8.7 -B -X utf8 -m unittest discover -s tests -t .",
                           "tests": 2251, "skipped": 13, "seconds": 311.595, "ok": True},
            "stage639": {"file": "tests/test_stage639.py", "tests": 6, "ok": True},
            "stage638": {"file": "tests/test_stage638.py", "tests": 15, "ok": True},
        },
        "publication": {
            "generation": 118,
            "publication_id": "135b8bb6cb7544fdb141cb08da561e41",
            "run_id": "20261222T073841-screen-3be3d1",
            "context_id": "0acc584eae3df8081083513507e86e42",
            "nav_as_of": "2026-12-21", "metric_as_of": "2026-12-21",
            "unchanged_in_this_round": True,
            "boards": {"bond_stable": 12, "bond_enhanced": 2, "bond_core": 3,
                       "bond_core10": 1, "bond_long": 1, "bond_watch": 87,
                       "bond_locked": 9, "bond_rookie": 30},
        },
        "layers": {"enhanced": {"counts": (facts.get("enhanced") or {}).get("counts"),
                                "funnel": (facts.get("enhanced") or {}).get("funnel")}},
        "dynamic_research": {
            "strategy": "enhanced_dynamic_v2", "research_only": True,
            "counts": (facts.get("dynamic") or {}).get("counts"),
            "styles": {k: {kk: v.get(kk) for kk in ("status", "shares", "families",
                                                    "effective_families", "threshold",
                                                    "median_net_return_pct", "passed_shares",
                                                    "passed_families", "score_status_counts")}
                       for k, v in ((facts.get("dynamic") or {}).get("styles") or {}).items()},
            "research_candidates": ["010803", "003167", "290009", "530009"],
        },
        "acceptance": {
            "script": "audit/2026-12-api-audit/stage639/capture_stage639.cjs",
            "generation": 118, "checks": len(checks),
            "passed": sum(1 for c in checks if c.get("pass")),
            "failed": sum(1 for c in checks if not c.get("pass")),
            "screenshots": 5, "page_errors": 0,
            "output_dir": "audit/ui/stage639/deployed",
        },
        "replay_v2": {
            "generations": [{"generation": g.get("generation"), "counts": g.get("counts"),
                             "research": [x.get("fcode") for x in g.get("research_candidates", [])]}
                            for g in replay.get("generations", [])],
        },
        "verify_db": {"generation": 118, "files_checked": 170, "ok": True},
        "pending": [
            "P1-B out-of-sample/forward validation; formal switch stays RESEARCH_ONLY",
            "12 enhanced pending families issuer/top10 evidence",
            "strict PIT per-field shadow validation",
            "pressure reinvestment extended shadow validation",
            "2027 official trading calendar",
            "natural scheduler 3/3 (1/3; next window 2026-12-22 22:50)",
            "Windows backup.restore reports colon filename",
            "Gen118 PROTECTED recovery point before next production write",
            "Q1/Q2 raw_missing=10 and earlier-quarter inspection",
        ],
    }
    (DELIV / "production_facts_stage639.json").write_text(
        json.dumps(prod_facts, ensure_ascii=False, indent=2), encoding="utf-8")

    shot_files = sorted(UI.glob("*.png")) + sorted(UI.glob("*.csv")) + [
        UI / "checks.json", UI / "screenshot_index.json", UI / "facts.json"]
    _zip(DELIV / "ui_screenshots_stage639_deployed.zip", [p for p in shot_files if p.is_file()], UI)

    review_zip = DELIV / "code_review_stage639.zip"
    paths = ["CHANGELOG.md", "README.md", "config/app.yaml", "deploy/docker/Dockerfile",
             "fundana/__init__.py", "fundana/metrics/pit.py", "fundana/metrics/totalreturn.py",
             "fundana/screen/dynamic_enhanced.py", "tests/test_stage638.py",
             "tests/test_stage639.py", "web/app.js",
             "audit/2026-12-api-audit/stage639/dynamic_replay_v2.py"]
    diff = _git("diff", BASE, DEPLOY, "--", *paths)
    log = _git("log", "--oneline", f"{BASE}..{DEPLOY}")
    head_script = _git("show", "6b06830:audit/2026-12-api-audit/stage639/capture_stage639.cjs")
    with zipfile.ZipFile(review_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("README.txt",
                    "Stage 6.39 code review package\n"
                    f"source base: {BASE}\n"
                    f"deployment commit: {DEPLOY}\n"
                    "acceptance script: 6b06830 (post-deploy probe filter fix)\n"
                    "Source diff/files are read from final git objects at deployment commit.\n")
        zf.writestr("commit_log.txt", log)
        zf.writestr("code_diff.patch", diff)
        for rel in paths:
            if rel.startswith("audit/"):
                continue
            blob = subprocess.check_output([GIT, "-C", str(ROOT), "show", f"{DEPLOY}:{rel}"])
            zf.writestr("files_at_deploy/" + rel, blob)
        zf.writestr("acceptance_at_6b06830/capture_stage639.cjs", head_script)

    entries = [
        ("audit_report.md", "Stage 6.39 审计报告"),
        ("findings_closure_matrix.md", "闭环矩阵"),
        ("next_phase_plan.md", "Stage 6.40 下一步计划"),
        ("production_acceptance_log.md", "生产验收日志"),
        ("production_facts_stage639.json", "Gen118/v2 动态/验收/CI/回放事实"),
        ("source_test_results.json", "本地/镜像测试、UI 验收、CI 与回放摘要"),
        ("ui_screenshots_stage639_deployed.zip", "5 张 1440/390 截图 + checks/facts/index + 导出 CSV"),
        ("code_review_stage639.zip", "86905c6..51d462f 源码 diff + 部署提交文件（最终 git 对象）"),
    ]
    src = {
        "stage": "6.39", "version": "1.8.7", "deployment_commit": DEPLOY,
        "image": IMAGE, "image_sha256": IMAGE_SHA,
        "local_full": prod_facts["tests"]["local_full"],
        "image_full": prod_facts["tests"]["image_full"],
        "stage639_tests": prod_facts["tests"]["stage639"],
        "stage638_tests": prod_facts["tests"]["stage638"],
        "production_verify_db": prod_facts["verify_db"],
        "ui_acceptance": prod_facts["acceptance"],
        "ci": prod_facts["ci"],
        "replay_v2": prod_facts["replay_v2"],
    }
    (DELIV / "source_test_results.json").write_text(
        json.dumps(src, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = ["# Stage 6.39 交付索引（1.8.7）", "",
             "- 版本：`1.8.7`；镜像 `fundana:1.8.7`（image `" + IMAGE_SHA + "`，GIT_SHA `51d462f`，tag `v1.8.7`）",
             "- 正式榜单：**Gen118** `135b8bb6cb7544fdb141cb08da561e41`（run `20261222T073841-screen-3be3d1`，context `0acc584eae3df8081083513507e86e42`，nav/metric 2026-12-21；八榜 12/2/3/1/1/87/9/30；本轮未改 publication/screen_decision/日报）",
             "- 迁移：无；schema 0083 / healthz 100 表；`verify --db` 170 文件 `ok=true`；api/scheduler healthy",
             "- 测试：本地 **2,278 tests OK（skipped=13，322.273s）**；镜像内 **2,251 tests OK（skipped=13，311.595s）**；`tests/test_stage639.py` 6 项、`tests/test_stage638.py` 15 项",
             "- 验收：**17/17 checks**、5 张 1440/390 截图、0 pageerror（`audit/ui/stage639/deployed/`）",
             "- CI：run `50940578887` success；artifact `browser-artifacts` 655,502 字节 `sha256:3ccde23a…`",
             "", "## 文件清单", "", "| 文件 | 说明 | 字节 | sha256 |", "|---|---|---:|---|"]
    for name, desc in entries:
        p = DELIV / name
        lines.append("| `%s` | %s | %d | `%s` |" % (name, desc, p.stat().st_size, _sha(p)))
    lines += ["", "## 关键结论", "",
              "- **动态研究 v2**：净收益按真实 1 万元/365 日申购赎回现金流（持续费不再重复扣）；365 日/回撤/四窗口共用事件复权经济链并按 as_of 截断事件；独立硬门为原3年历史、规模时点、绝对回撤 8%/8%/5%、经理、风险与持仓。Gen118 过线 422 份额/226 家族，硬门后研究候选 4（010803、003167、290009、530009）；016670 绝对回撤阻断、024095 历史阻断；RESEARCH_ONLY。",
              "- **严格 PIT 路径**：`metrics.pit.resolve(mode=\"strict\", decision_at=...)` 只接受决策时刻前原始行，补全需可证；事后补全计入 `posthoc_unavailable_rows`。",
              "- **用户入口**：基金名/详情 `run_id` 深链修复；动态「研究证据」与「正式证据」分离；异步加载计数一致；390 首屏候选行通过。",
              "- **未完成**：P1-B 样本外/前瞻（IC/DSR）、12 个待核家族补证、严格 PIT 逐字段影子、压力复投扩展、2027 日历、自然调度 3/3（1/3）、Windows 恢复冒号文件名、Gen118 PROTECTED 恢复点。",
              "", "详见 `audit_report.md`、`findings_closure_matrix.md`、`production_acceptance_log.md`、`next_phase_plan.md` 与 `production_facts_stage639.json`。"]
    (DELIV / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"deliverables": [p.name for p in sorted(DELIV.iterdir())]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
