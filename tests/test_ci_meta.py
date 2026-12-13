"""CI 元测试（D-CI-01）：把 .github/workflows/ci.yml 的纪律钉成断言。

背景：workflow 是唯一一处"改了没人测"的代码——它不参与单元测试，跑错了
要等下次 push 才知道。这个文件用纯静态检查把它锁住：

  * 权限只有 contents: read，不出现 secrets，不出现 pull_request_target；
  * 每个 job 都有 runs-on + timeout-minutes；
  * 普通 job 的 concurrency 是 cancel-in-progress: true，镜像 job 是 false；
  * image 只在 workflow_dispatch 且 build_image=true 时跑，且必须带
    上下文检查 / digest 固定 / GIT_SHA+BUILD_VERSION / docker save / 回灌校验；
  * browser 自足（不 needs backend、不碰 8091 生产端口），失败产物要上传；
  * 前端判定走 STATIC_ASSET_VERIFIED（无打包器、不引入 React/Vite）；
  * paths-ignore 只忽略纯文档，不会漏测代码/依赖/CI/前端/契约；
  * 辅助脚本自身可用（.dockerignore 检查通过、静态资产判定成立）。

这些都是"门禁不可降"的机械表达（AGENTS.md §4），改动 workflow 时若破坏它们，
本地 python -m unittest tests.test_ci_meta -v 立刻红。
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[1]
WORKFLOW = REPO / ".github" / "workflows" / "ci.yml"
SCRIPTS_CI = REPO / "scripts" / "ci"

if not WORKFLOW.is_file():
    # 镜像内刻意不含 CI 配置（.dockerignore 排除 .github/），这些断言只在仓库里成立。
    # 直接 skip 而不是让 4 个用例报 FileNotFoundError：镜像内全量回归必须是绿的，
    # 否则「镜像内回归通过」这条证据就没法用。
    raise unittest.SkipTest(
        "CI 元测试只在仓库内成立：镜像不含 .github/workflows/ci.yml")

sys.path.insert(0, str(SCRIPTS_CI))

import docker_context_check  # noqa: E402
import static_assets  # noqa: E402
import verify_image  # noqa: E402


def load_workflow() -> dict:
    with WORKFLOW.open(encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def trigger(data: dict) -> dict:
    # PyYAML 把裸 on: 解析成布尔 True
    return data.get(True) or data.get("on") or {}


def job_steps(job: dict) -> list:
    return job.get("steps") or []


def step_text(job: dict) -> str:
    """把一个 job 的所有 step 摊平成文本，便于做"必须出现某命令"的断言。"""
    parts = []
    for step in job_steps(job):
        parts.append(str(step.get("name") or ""))
        parts.append(str(step.get("run") or ""))
        parts.append(str(step.get("uses") or ""))
        with_block = step.get("with") or {}
        parts.append(str(with_block.get("path") or ""))
        parts.append(str(with_block.get("name") or ""))
    return "\n".join(parts)


class WorkflowShapeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_workflow()
        cls.jobs = cls.data["jobs"]

    def test_workflow_exists_and_parses(self):
        self.assertTrue(WORKFLOW.is_file(), "缺少 .github/workflows/ci.yml")
        self.assertIsInstance(self.jobs, dict)
        self.assertGreaterEqual(len(self.jobs), 4)

    def test_single_workflow_file(self):
        workflows = sorted(p.name for p in (REPO / ".github" / "workflows").glob("*.yml"))
        self.assertEqual(workflows, ["ci.yml"], "只保留一个工作流，避免重复跑：%s" % workflows)

    def test_permissions_read_only(self):
        self.assertEqual(self.data.get("permissions"), {"contents": "read"})
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertNotIn("write-all", text)
        for bad in ("pull_request_target", "id-token: write", "packages: write"):
            self.assertNotIn(bad, text, "workflow 不该出现 %s" % bad)

    def test_no_secrets_or_credentials(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertNotIn("secrets.", text, "CI 不做业务调用，不需要任何 secrets（AGENTS.md §2）")
        for pattern in ("password", "api_key", "API_KEY", "BEGIN PRIVATE KEY", "ghp_", "Bearer "):
            self.assertNotIn(pattern, text, "workflow 里不该出现凭据片段：%s" % pattern)

    def test_no_deploy_or_collection(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        for forbidden in ("docker push", "docker compose up", "compose.yaml up",
                          "python -m fundana", "curl -X POST"):
            self.assertNotIn(forbidden, text, "Actions 只做验证，不做部署/采集：%s" % forbidden)

    def test_every_job_has_runner_and_timeout(self):
        for name, job in self.jobs.items():
            self.assertIn("runs-on", job, "%s 缺 runs-on" % name)
            timeout = job.get("timeout-minutes")
            self.assertIsInstance(timeout, int, "%s 必须显式设置 timeout-minutes" % name)
            self.assertGreater(timeout, 0)
            self.assertLessEqual(timeout, 60, "%s 的 timeout 过大，会拖住额度" % name)

    def test_required_jobs_present(self):
        for name in ("backend", "frontend-static-verified", "browser", "image", "image-verify"):
            self.assertIn(name, self.jobs, "缺少 job：%s" % name)

    def test_concurrency_policy(self):
        for name, job in self.jobs.items():
            conc = job.get("concurrency") or {}
            self.assertIn("group", conc, "%s 需要 concurrency.group" % name)
            self.assertIn("cancel-in-progress", conc, "%s 需要显式 cancel-in-progress" % name)
            if name.startswith("image"):
                self.assertFalse(conc["cancel-in-progress"],
                                 "%s 是镜像流水线，取消会留下半截 artifact" % name)
            else:
                self.assertTrue(conc["cancel-in-progress"],
                                "%s 的旧 run 应被新 push 取消" % name)

    def test_trigger_paths_do_not_skip_code(self):
        trig = trigger(self.data)
        for event in ("push", "pull_request"):
            self.assertIn(event, trig, "缺 %s 触发" % event)
            cfg = trig[event] or {}
            self.assertEqual(cfg.get("branches"), ["main"])
            ignored = cfg.get("paths-ignore") or []
            self.assertTrue(ignored, "%s 应显式声明 paths-ignore（只忽略纯文档）" % event)
            for pattern in ignored:
                self.assertTrue(pattern.endswith(".md") or pattern.startswith("audit/reports"),
                                "paths-ignore 不该忽略可能影响测试的路径：%s" % pattern)
            self.assertNotIn("paths", cfg,
                             "%s 用 paths 白名单容易漏测；改用 paths-ignore 只排除文档" % event)


class ImageJobTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_workflow()
        cls.jobs = cls.data["jobs"]
        cls.image = cls.jobs["image"]
        cls.verify = cls.jobs["image-verify"]
        cls.image_text = step_text(cls.image)
        cls.verify_text = step_text(cls.verify)

    def test_dispatch_input_default_false(self):
        dispatch = trigger(self.data)["workflow_dispatch"]
        inputs = dispatch["inputs"]
        self.assertIn("build_image", inputs)
        self.assertFalse(inputs["build_image"]["default"], "镜像构建默认必须关闭")
        self.assertEqual(inputs["build_image"]["type"], "boolean")

    def test_image_gated_on_dispatch_input(self):
        cond = self.image.get("if") or ""
        self.assertIn("workflow_dispatch", cond)
        self.assertIn("build_image", cond)
        self.assertIn("'true'", cond)

    def test_image_depends_on_verification(self):
        needs = self.image.get("needs") or []
        needs = [needs] if isinstance(needs, str) else needs
        self.assertIn("backend", needs, "镜像必须在后端全量测试通过后才构建")

    def test_context_check_before_build(self):
        self.assertIn("scripts/ci/docker_context_check.py", self.image_text)
        self.assertLess(self.image_text.index("docker_context_check.py"),
                        self.image_text.index("docker build"),
                        "上下文检查必须排在 docker build 之前")

    def test_base_image_pinned_by_digest(self):
        # digest 写在 job 级 env（BASE_DIGEST），所以整份 job 一起看
        job_text = str(self.image)
        self.assertIn("sha256:", job_text, "基础镜像必须按 digest 固定")
        self.assertIn("BASE_DIGEST", self.image_text, "pull/tag 步骤要真的用上 digest")
        self.assertIn("--pull=false", self.image_text,
                      "已按 digest 固定，build 时不要再 pull 浮动 tag")

    def test_build_args_carry_identity(self):
        self.assertIn("GIT_SHA", self.image_text)
        self.assertIn("BUILD_VERSION", self.image_text)
        self.assertIn("GITHUB_SHA", self.image_text)
        self.assertIn("sha-", self.image_text, "非 tag 触发时版本应是 sha-<short>")

    def test_artifact_roundtrip(self):
        self.assertIn("docker save", self.image_text)
        self.assertIn("gzip", self.image_text)
        self.assertIn("upload-artifact", self.image_text)
        self.assertIn("download-artifact", self.verify_text)
        self.assertIn("docker load", self.verify_text)
        self.assertIn("scripts/ci/verify_image.py", self.verify_text)
        self.assertIn("sha256sum -c", self.verify_text, "回灌前先校验 artifact 完整性")

    def test_verify_checks_id_labels_arch(self):
        self.assertIn("--meta", self.verify_text)
        self.assertIn("--expected-sha", self.verify_text)
        self.assertIn("--expected-arch", self.verify_text)
        self.assertEqual(self.verify.get("needs"), "image")


class BrowserJobTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load_workflow()
        cls.browser = cls.data["jobs"]["browser"]
        cls.text = step_text(cls.browser)

    def test_self_contained(self):
        self.assertIsNone(self.browser.get("needs"),
                          "browser job 必须自足：不能依赖 backend 的产物")
        self.assertNotIn("8091", self.text, "不能依赖宿主/生产的 127.0.0.1:8091")
        self.assertIn("browser_job.py", self.text)

    def test_playwright_pinned(self):
        env = self.data.get("env") or {}
        version = env.get("PLAYWRIGHT_VERSION")
        self.assertRegex(str(version), r"^\d+\.\d+\.\d+$", "Playwright 必须 pin 到具体版本")
        self.assertIn("playwright install", self.text)
        self.assertIn("chromium", self.text)

    def test_artifacts_uploaded_always(self):
        uploads = [s for s in job_steps(self.browser) if "upload-artifact" in str(s.get("uses"))]
        self.assertEqual(len(uploads), 1, "browser job 需要一个 upload-artifact")
        self.assertEqual(uploads[0].get("if"), "always()", "失败也要上传截图/facts.json")
        self.assertIn("audit-artifacts/browser", str(uploads[0].get("with", {}).get("path")))

    def test_script_asserts_required_behaviours(self):
        script = (REPO / "audit" / "ui" / "ci" / "browser_checks.mjs").read_text(encoding="utf-8")
        for anchor in ('waitForEvent("download"', "saveAs(", "#cmp-body",
                       "rank-cards", "[object", "390", "BROWSER_CHECKS_PASSED"):
            self.assertIn(anchor, script, "浏览器脚本缺少断言锚点：%s" % anchor)


class FrontendStaticTest(unittest.TestCase):
    def test_no_bundler_in_repo(self):
        for name in ("package.json", "vite.config.js", "rollup.config.js", "webpack.config.js"):
            self.assertFalse((REPO / name).exists(),
                             "前端若引入打包器，STATIC_ASSET_VERIFIED 判定失效：%s" % name)

    def test_static_asset_verdict_holds(self):
        result = static_assets.check(REPO)
        self.assertEqual(result["verdict"], "STATIC_ASSET_VERIFIED", result["problems"])
        self.assertEqual(result["bundlers"], [])
        self.assertEqual(result["module_lines"], 0, "web/app.js 必须是经典脚本，不能有顶层 import/export")
        self.assertTrue(any(a["path"] == "web/app.js" for a in result["assets"]))

    def test_workflow_runs_static_asset_check(self):
        data = load_workflow()
        text = step_text(data["jobs"]["frontend-static-verified"])
        self.assertIn("scripts/ci/static_assets.py", text)
        self.assertIn("node --check web/app.js", text)
        self.assertIn("check_ui_contract.py", text)
        self.assertNotIn("vite", text.lower(), "不要引入 React/Vite 构建")


class HelperScriptsTest(unittest.TestCase):
    def test_dockerignore_contract(self):
        result = docker_context_check.check(REPO)
        self.assertTrue(result["ok"], result["problems"])
        self.assertGreaterEqual(result["dockerignore_patterns"], 30)
        self.assertEqual(result["reserved"], [])

    def test_is_ignored_semantics(self):
        patterns = ["var/", ".env", "*.db", "audit/"]
        self.assertTrue(docker_context_check.is_ignored("var/db/fundana.db", patterns))
        self.assertTrue(docker_context_check.is_ignored("var/db/fundana.db-wal", patterns))
        self.assertTrue(docker_context_check.is_ignored("a/b/x.db", patterns),
                        "无斜杠 pattern 命中任意层 basename")
        self.assertTrue(docker_context_check.is_ignored("audit/reports/current/a.md", patterns))
        self.assertFalse(docker_context_check.is_ignored("web/app.js", patterns))
        self.assertFalse(docker_context_check.is_ignored("fundana/api/server.py", patterns))

    def test_sha_matches_semantics(self):
        full = "4e277cd1b2c3d4e5f60718293a4b5c6d7e8f9012"
        self.assertTrue(verify_image.sha_matches(full, "4e277cd"))
        self.assertTrue(verify_image.sha_matches("4e277cd", full))
        self.assertTrue(verify_image.sha_matches(full, full))
        self.assertFalse(verify_image.sha_matches(full, "deadbeef"))
        self.assertFalse(verify_image.sha_matches(full, None))
        self.assertFalse(verify_image.sha_matches(full, ""))

    def test_scripts_are_importable_and_cli_clean(self):
        for name in ("fixture_db", "serve_fixture", "browser_job", "static_assets",
                     "docker_context_check", "verify_image"):
            self.assertTrue((SCRIPTS_CI / (name + ".py")).is_file(), "缺少 scripts/ci/%s.py" % name)
        for path in SCRIPTS_CI.glob("*.py"):
            source = path.read_text(encoding="utf-8")
            compile(source, str(path), "exec")  # 语法必须成立
            self.assertNotIn("immutable=1", source, "只读探针不要用 immutable=1")
            self.assertNotIn("mode=rw", source, "只读探针不要用读写模式")


if __name__ == "__main__":
    unittest.main()
