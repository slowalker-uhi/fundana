# Stage 6.23 交付文件夹（唯一当前交付）

> 每轮一个文件夹 `audit/deliverables/stageNNN/`；旧轮次本地清除，历史文字见 git 历史
> （`git log -- audit/deliverables/stage622`）。原始证据与探针脚本在 `audit/2026-12-api-audit/`，
> 不复制进本目录。**截图 ZIP 与 PNG 被 .gitignore 忽略，不能声称可从 git 恢复。**

## 文件

| 文件 | 字节 | sha256 |
| --- | --- | --- |
| `audit_report.md` | 10366 | `4bc466111c2a9b36bc62f0dfc45007ca20895155c1af7d4f0eb5f13f9f3af40a` |
| `source_test_results.json` | 12708 | `2b85a937e3fd6611d1917eba5ed113e0f5dfb378d3ddf5d12f3675600edfe07d` |
| `production_acceptance_log.md` | 4848 | `85c04ffdfbc1f5dad938658bf10e4a660f9a7ddba1dc44b6c4d47479d7887565` |
| `findings_closure_matrix.md` | 2980 | `f20288a15f09feec7149d7fb6df8fa69fe6846eaf7c4a1bf1c587bb8e5b4cbc2` |
| `next_phase_plan.md` | 2452 | `59b725d85c77042a354b1adbebe8d7a8c0cdc52f5b355b4f8c9db91bbb1a3f01` |
| `ui_screenshots_stage623_deployed.zip` | 570567 | `ebcbe633416634beb70f28de6faf231567a6aa406910cef2ae9a7f7febb7e8c3` |

`ui_screenshots_stage623_deployed.zip`：1.0.36 真实生产 5 图（榜单含 hold 状态 / 自选 / 对比 /
详情 / 移动 390）+ screenshot_index.json + README + facts.json。**非完整交付包**：
未覆盖全部 8 榜、详情各分区、自选写操作与导出下载、移动 360。

## 本轮一句话结论

DUE-01 根因（`decide()` 丢顶层 `due_strict`）与 HOLD-02 早退独立任务已修并在生产验证；
真实业务阻断是 strict due 7723/7987=96.6946%（差 25 只），hold 保持、采集/研究继续。
forward 配置读取 bug（`unhashable type: 'dict'`）已修，成熟前瞻刷新首次真实跑通（matured 2065）。
