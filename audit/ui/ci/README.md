# audit/ui/ci —— CI 浏览器验收

本目录只有一份脚本：browser_checks.mjs（Playwright，11 条断言，非 0 退出即失败）。

配套的 fixture 库与服务在 scripts/ci/：

- scripts/ci/fixture_db.py —— 合成 fixture 库（真实迁移全量建表，5 只基金覆盖 yes/no/unknown/conflicting/未提供）
- scripts/ci/serve_fixture.py —— 用真实 fundana.api.server 起隔离服务（默认 127.0.0.1:18091，同源托管 web/）
- scripts/ci/browser_job.py —— 建库 → 起服务 → 跑本目录脚本 → 无论成败 kill 服务

本地跑（Windows / Linux 均可，端口用非生产端口）：

    python scripts/ci/browser_job.py --port 18091 --rebuild

CI 里由 .github/workflows/ci.yml 的 browser job 调用，Playwright 版本 pin 在 workflow 的
PLAYWRIGHT_VERSION（1.66.0）。断言清单与判定理由见
audit/2026-12-api-audit/stage618/ci/ci_plan.md。
