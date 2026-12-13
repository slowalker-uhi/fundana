# D-CI-01 · CLOUD_FIRST CI 迁移（GitHub Actions）

> 状态三态（AGENTS.md §4）：**代码实现**已完成；**隔离验证**已完成（本机 Windows + MSYS，明细见 §6）；
> **生产生效**不适用（Actions 只做验证，不进生产），hosted runner 首跑 = **UNVERIFIED**（§7 待 lead 验证清单）。

## 1. 一句话结论

在原有 ci.yml 上扩展为 **5 个 job、一个文件**：backend / frontend-static-verified / browser / image / image-verify。
前端是原生 HTML/JS（无打包器），因此**不引入 React/Vite**，CI 输出 STATIC_ASSET_VERIFIED；浏览器验收跑在
**隔离 fixture 服务**上，不碰生产 127.0.0.1:8091；镜像构建**默认关闭**，只在手动 workflow_dispatch +
build_image=true 时跑，且必须过"回灌校验"。

## 2. 文件清单（本次新增/修改）

| 交付物 | 路径 | 说明 |
| --- | --- | --- |
| 工作流（唯一） | .github/workflows/ci.yml | 扩展现有文件，未新建重复工作流 |
| 前端静态资产判定 | scripts/ci/static_assets.py | 无打包器 → STATIC_ASSET_VERIFIED；资源引用完整性；app.js 顶层模块语句必须为 0 |
| Docker 上下文检查 | scripts/ci/docker_context_check.py | .dockerignore 覆盖 .git/.env/var/backups/raw/DB；必需文件未被误伤；Windows 保留名 |
| 镜像回灌校验 | scripts/ci/verify_image.py | 只读 docker image inspect：Id / labels(GIT_SHA,BUILD_VERSION) / 架构 |
| fixture 库 | scripts/ci/fixture_db.py | 合成库（5 只基金、40 个净值日、7 个指标周期），真实迁移全量建表 |
| fixture 服务 | scripts/ci/serve_fixture.py | 真实 fundana.api.server + 临时库 + 同源 web/，端口 18091（非生产） |
| 浏览器 job 编排 | scripts/ci/browser_job.py | 建库 → 起服务 → 跑 Playwright → 无论成败都 kill 服务 |
| 浏览器断言 | audit/ui/ci/browser_checks.mjs | 11 条断言，非 0 退出，截图/facts.json 上传 |
| 元测试 | tests/test_ci_meta.py | 28 项：把 workflow 纪律钉成断言 |
| 构建上下文规则 | .dockerignore | 追加 build/ .ci/ audit-artifacts/ node_modules/ |

**关于目录选择**：fixture server 与校验脚本放在 scripts/ci/（任务写作用域里"新增校验脚本"的位置），
因为它们由 workflow 直接调用、且被 tests/test_ci_meta.py 导入；浏览器断言放在 audit/ui/ci/，与既有的
audit/ui/stage612/_tools/cdp.mjs、stage617/_tools/capture617.mjs 同族，便于对照。没有在
audit/2026-12-api-audit/stage618/ci/ 里复制一份脚本——AGENTS.md §6 明确"不无限增加测试脚本、代码副本"。

## 3. 每个 job 的触发条件 / 预计耗时 / 失败拦什么

| job | 触发 | 预计耗时 | 失败会拦住什么 |
| --- | --- | --- | --- |
| backend · 后端全量测试 | push/PR（除纯文档）+ dispatch | ~1m20s（沿用实测 1m14s + 上下文检查约 5s） | 1,826 项单测、compileall、前后端契约、.dockerignore 漂移。任何一条红都不该合并 |
| frontend-static-verified · 前端静态资产 | 同上 | ~50s | web/app.js 与全部 .mjs 的语法、STATIC_ASSET_VERIFIED 判定（打包器/资源缺失/模块语句）、UI 字段契约。拦住"前端悄悄变成需要构建"和"资源引用 404" |
| browser · 隔离浏览器端到端 | 同上（独立自足，不 needs backend） | ~3–4m | 真实浏览器里的字段绑定、移动 390×844 首屏、搜索、对比、CSV 落盘、unknown/未提供状态、零 pageerror。拦住"接口对了但页面没渲染"这类只有点开才发现的回归 |
| image · 候选镜像构建 | **仅** workflow_dispatch 且 build_image=true；且需 backend + frontend-static-verified 先绿 | ~6–9m | 上下文里混入 .git/.env/DB/备份；基础镜像浮动；GIT_SHA/BUILD_VERSION 没进镜像；产物不完整 |
| image-verify · 回灌校验 | 同 image（needs: image） | ~1–2m | artifact 损坏（sha256）、docker load 失败、**image ID / labels / 架构与构建时不一致** |

普通 job 的 concurrency group 是 ci-<job>-<ref> + cancel-in-progress: true（新 push 取消旧 run）；
image / image-verify 用 cancel-in-progress: false —— 中途取消会留下半截 artifact，重跑比排队贵。
group 里带 job 名是必要的：若三个 job 共用一个 group，同一次 run 内 frontend 会把 backend 取消掉。

## 4. 前端"真实构建"判定

仓库里**没有** package.json / vite.config.* / rollup.config.* / webpack.config.*，web/ 只有
index.html(3.2 KB) + app.js(259 KB，经典脚本，顶层 import/export = 0) + styles.css(36 KB)。
因此"真实构建"这件事在本项目 **NOT_APPLICABLE**，等价物是三步：

1. node --check web/app.js + 全部 .mjs 驱动语法检查；
2. scripts/ci/static_assets.py → 打印 STATIC_ASSET_VERIFIED（无打包器、index.html 引用的资源都真实存在、
   app.js 不是 ESM、没有 node_modules/dist 入库）；
3. scripts/check_ui_contract.py（既有，字段↔DOM↔DB 三方对齐）。

如果哪天真的引入打包器，static_assets.py 会立刻判 STATIC_ASSET_UNVERIFIED 并说明"CI 需要改成真实构建"，
tests/test_ci_meta.py::FrontendStaticTest 也会红——判定不会静默失效。

## 5. 隔离浏览器 job 怎么做到"不碰生产"

- **fixture 库**：fixture_db.py 用真实迁移（fundana/db.py migrate）在临时路径建库，插入 5 只合成基金
  （007001/007002/007003/004000/004001），覆盖 confirmed_yes / confirmed_no / unknown / conflicting 与
  **无申赎快照（前端应显示"未提供"）** 五种状态；q=007 恰好 3 只，供搜索断言。
- **fixture 服务**：serve_fixture.py 直接起 fundana.api.server.serve()，把 cfg.app['db']['path'] 覆盖成
  临时库绝对路径（Config.db_path 是 root / path，绝对路径会覆盖 root），web_dir 仍是仓库 web/ → 同源托管。
  端口 18091，**不是** 8091。
- **编排**：browser_job.py 用 subprocess 起服务、轮询 /api/v1/healthz 或 ready 文件、跑 node 脚本，
  finally 里 terminate(10s) → kill，退出码透传 node 的。
- **Playwright pin**：PLAYWRIGHT_VERSION: 1.66.0（npm 2026-12-10 发布）；npm install playwright@1.66.0 到
  RUNNER_TEMP/pw 后软链 node_modules 到仓库根——ESM 不认 NODE_PATH，必须靠目录解析。

11 条断言（任一失败 → 非 0 退出，截图 + facts.json 用 actions/upload-artifact 上传，if: always()）：
rankings-load、field-binding-headers、field-binding-values、csv-download、buyable-states、compare-two、
search-typeahead、search-rankings-filter、mobile-core-first-screen、mobile-all-columns-buyable、no-page-errors。

## 6. 本机隔离验证（已完成，可复现）

| 验证 | 命令 | 结果 |
| --- | --- | --- |
| workflow YAML | yaml.safe_load + 结构断言 | 5 job 全部解析；tests/test_ci_meta.py **28 项 OK（2.4s）** |
| workflow 内 bash | 抽出 20 段 run 逐个 bash -n | **20/20 通过**；image job 内嵌 heredoc Python 亦 compile() 通过 |
| 静态资产判定 | .venv/Scripts/python.exe scripts/ci/static_assets.py | STATIC_ASSET_VERIFIED；资源 2 个；app.js 259,931 B；模块语句 0 行 |
| 上下文检查 | ... docker_context_check.py | CONTEXT_CHECK_OK；41 条规则；15 类敏感路径全被忽略；无保留名 |
| 镜像校验（正向） | ... verify_image.py --image fundana:1.0.29 --expected-sha 4e277cd --expected-version 1.0.29 --expected-id sha256:fa52fe24... | IMAGE_VERIFY_OK（真实生产镜像只读 inspect） |
| 镜像校验（反向） | 同上但 --expected-sha deadbeef --expected-version 9.9.9 --expected-arch linux/arm64 | IMAGE_VERIFY_FAILED 4 项，exit 1 —— 不会假绿 |
| fixture 全链路 | ... browser_job.py --port 18092 --script <CDP 探针> | 服务起在 18092、ready、node exit 0、服务被 terminate |
| 断言锚点 | CDP 探针（audit/ui/stage612/_tools/cdp.mjs）跑同一批 DOM 断言 | 桌面 12 项、移动卡片 5 张全部符合；可申购文案来自 labels 契约、无 [object Object] |
| CSV 契约 | curl '.../rankings?board=bond_stable&fmt=csv' | 200 + Content-Disposition；BOM+CRLF；51 列；首列"排名"、第 2 列"基金代码"；5 行数据 |

顺带发现并已由前端负责同事修掉的真实缺陷：web/app.js:1805 窄屏卡片把 buyableInner() 返回的对象直接拼进
rankMetricCell，移动端 5 张卡都显示"可申购 [object Object]"（桌面表格走 spec.html 所以长期没暴露）。
浏览器断言保留"不得出现 [object"这一条，防止回退。

## 7. 等云端首跑验证的（UNVERIFIED）

1. ubuntu-latest 上 npx playwright install --with-deps chromium 能否顺利装（依赖 apt + sudo）；
2. Playwright 1.66.0 的 page.waitForEvent('download') / :has-text() / acceptDownloads 在 Linux headless 下的实际行为；
3. fixture 服务在 Linux runner 的绑定/端口回收（本机是 Windows，进程回收路径略有差异）；
4. docker build --pull=false + docker save | gzip + docker load 全链路（本机**未执行 docker build**，遵守任务约束）；
5. 首跑总时长与 timeout-minutes 的余量（尤其 browser 25m / image 40m）。

推送后验证方式（lead）：

    gh run list --workflow=ci.yml --limit 3
    gh run watch <run-id>
    gh run view <run-id> --log-failed
    # 镜像试点（默认关闭，需显式开）
    gh workflow run ci.yml -f build_image=true
    gh run download <run-id> -n browser-artifacts -D /tmp/ci-artifacts

## 8. NOT_APPLICABLE / 明确不做的，以及理由

| 项 | 判定 | 理由 |
| --- | --- | --- |
| 前端打包构建（vite/rollup/webpack） | NOT_APPLICABLE | 仓库无打包器，前端是静态资产；引入构建链会违背"不引入 React/Vite"且增加额度 |
| ESLint / tsc / 前端 lint | NOT_APPLICABLE | 无 ESLint/TS 配置；app.js 是经典脚本，node --check 已覆盖语法 |
| 代码覆盖率阈值门禁 | NOT_APPLICABLE | 90% 是**全量应披露池**的数据覆盖率（读生产库 publication），不是代码覆盖率；CI 不碰生产库，硬凑一个代码覆盖率阈值等于造假门禁 |
| 生产库读取 / 数据采集 / 部署发布 | NOT_APPLICABLE | AGENTS.md §2 明确禁止；tests/test_ci_meta.py 用断言锁死（无 secrets、无 docker push、无 compose up） |
| 镜像推送 registry / 打 latest | NOT_APPLICABLE | 只产 artifact，不推任何 registry，因此不需要任何凭据；标签规则 tag 或 sha-<short>，不覆盖已发布标签（§9.4） |
| 镜像内全量回归（docker run ... unittest） | DEFERRED（本地） | AGENTS.md §2：重型验证留本地/既有 Docker 环境，不占 Actions 额度 |
| macOS / Windows runner 矩阵 | NOT_APPLICABLE | 生产是 linux/amd64 单架构；多平台只增加额度不增加信息 |
| 多 Python 版本矩阵（3.10/3.11/3.12） | NOT_APPLICABLE | 部署固定 3.12（deploy/docker/Dockerfile），其它版本没有交付对象 |
| 定时采集（daily.yml） | NOT_APPLICABLE | 采集仍由 compose.yaml 的 scheduler 负责（§2），不恢复定时工作流 |
| pull_request_target / 写权限 / secrets | NOT_APPLICABLE | 只有 contents: read；元测试禁止出现这些字样 |

## 9. 已知取舍（写给未来的自己）

- paths-ignore 只忽略 **.md 与 audit/reports/**：纯文档改动不可能影响测试结果，其余一切（fundana/、web/、
  scripts/、tests/、requirements*.txt、deploy/、.github/、.dockerignore）都触发。**不用 paths 白名单**——
  白名单一旦漏一项就是漏测。副作用：如果以后把 ci 设成 required check，纯文档 PR 会一直 pending；届时要么
  手动 workflow_dispatch，要么去掉 paths-ignore。这条已写进元测试注释。
- image job needs: [backend, frontend-static-verified]：不拿没过测试的代码去构建镜像；不把 browser 也串进去
  是为了省 3–4 分钟（浏览器验证与镜像构建无因果关系）。
- 基础镜像 python:3.12-slim 固定 digest
  sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016（本机 docker buildx imagetools
  inspect 实测）。升级基础镜像 = 显式改这一行，不再"下次构建自动漂移"。
- browser 失败时上传 audit-artifacts/browser/**（截图 + facts.json）与 build/ci-fixture/browser-job.log；
  两者都在 .dockerignore 里，不会被带进镜像。
