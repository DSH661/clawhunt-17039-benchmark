# 失败记录 — 独立模型试做 run1（免费模型额度 429 中断）

- 会话：`ses_d338a9bbdffes9h09h4aV129bR`（title: Independent model trial #17039 run1）
- 模型：`opencode/deepseek-v4.1-flash-free`（provider `opencode`，variant `max`）；运行器 OpenCode `2.7.0`，agent `build`
- 沙箱：`C:\Users\17893\AppData\Local\Temp\opencode\trials\17039\model-trial-1`（仅含 instruction.md、task/TASK.md、task/docs、workspace/=task/initial 副本）
- 开始（UTC）：`2026-12-31T14:16:15.172Z` → 失败进入 idle：`2026-12-31T14:19:29.504Z`（194.33 s）
- 结果：`idle_outcome = failed`；最后一个 assistant 消息 `finish=error`，错误：
  `provider.go-active` HTTP 429 `FreeLimitGoActiveError`: "Free usage limit reached. Switch to an OpenCode Go model to keep going."
- 规模：19 条消息、89 个 part、75 次工具调用（{"read": 53, "ctx_search": 2, "shell": 9, "write": 9, "edit": 2}）
- Token（OpenCode 会话库原始值）：input 65,576 / output 13,922 / reasoning 17,351 / cache_read 513,536 / cache_write 0
- 中断前已写出但未完成的改动：8 个新增文件（docs/BASELINE.md、docs/CAPACITY.md、docs/DESIGN.md、records/management/__init__.py、records/management/commands/__init__.py、records/management/commands/archive_cold.py、records/migrations/0002_partition_archive.py、records/migrations/0003_indexes.py）+ 2 个修改文件（emr_site/settings.py、records/views.py）；未完成、未运行判分，仍原样保留在 `trials\17039\model-trial-1\workspace`。
- 处理：按买家要求「遵守原有安全限制，保留失败记录，评分高低不影响对记录完整性的判断」，run1 的原始 prompt、transcript（259,822 字节，sha256 `b5370219f67c24df676401eea0bf634c7757c9a4a051dfd6d3aea981011a436c`）、session-meta、process.md 与 `run1_failed.json` 全部保留在本目录；随后改用可用的 OpenCode Go 模型 `opencode-go/deepseek-v4.1-flash`（#max）在全新沙箱 `model-trial-2` 重新执行 run2（见上级目录 README.md）。
- 原始输出：`logs/model-trial-run1-failed.log`。
