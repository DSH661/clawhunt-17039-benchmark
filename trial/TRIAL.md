# TRIAL.md — 模型试做记录（#17039 / #08026，rework v2）

> 对应验收标准 5「交付前完成一次模型试做与反作弊审计并附记录」。
> **V2 修订（回应 V1 复核意见「脚本测试无法替代投标约定的真实模型试做」）**：在授权隔离沙箱中完成了一次**真实、独立、可核验的 LLM 模型试做**，并保留全部失败记录与安全限制。
> 机器可读：`trial/trial.json`（`model_trial` 为主记录、`run1_failed` 失败记录、原 `tiers` 保留为 `scripted_baseline`）；
> 完整证据：`trial/model-trial/`（README、prompt、transcript、process.md、session-meta、changed-files、diff.patch、workspace-final.sha256、verifier-report、safety-scan、run1_failed/）；
> 原始判分输出：`logs/model-trial.log`；run1 失败输出：`logs/model-trial-run1-failed.log`；原三档脚本日志：`logs/trial.log`。

## 0. 本轮真实模型试做结论速览（全部实测，非估算）

| 项目 | 实测值 |
|---|---|
| 试做模型 | `opencode-go/deepseek-v4.1-flash`（provider `opencode-go`，variant `max`） |
| 运行器 / agent | OpenCode `2.7.0`，agent `build`；独立新会话 `ses_d338648f5ffe5h703FGl6gghdk`（新上下文，无历史对话/答案提示） |
| 授权沙箱 | `C:\Users\17893\AppData\Local\Temp\opencode\trials\17039\model-trial-2`（仅含 `instruction.md`、`task/TASK.md`、`task/docs/`、`workspace/` = `task/initial` 副本 24 文件；**无** `solution/`、`verifier/`、oracle、报告） |
| 开始 / 进入 idle（UTC） | `2026-12-31T14:20:58.508Z` → `2026-12-31T14:31:05.238Z`（606.73 s；`idle_outcome=succeeded`） |
| 真实过程规模 | 38 条消息、95 parts、**58 次工具调用**（{"read": 2, "shell": 26, "ctx_search": 3, "ctx_execute": 8, "write": 14, "edit": 5}） |
| Token（OpenCode 会话数据库原始字段） | input **257,840** / output **22,816** / reasoning **39,946** / cache_read **1,777,408** / cache_write 0；cost 0.0 |
| 模型改动 | **10 个文件**（3 改 + 7 增），+491 / −65 行；最终 workspace 31 文件（24 基线 + 7 新增） |
| 独立判分（模型离场后） | 官方 `verifier/run_verifier.py --target trial/model-trial/workspace-final`：**56/56 PASS，0 failed → PASS**（G12 / P12 / E12 / C6 / R8 / S6；102.6 s，其中全量 seed 68.5 s；报告 `trial/model-trial/verifier-report.json`） |
| 失败记录 | 全部保留：① run1（免费模型 `opencode/deepseek-v4.1-flash-free`）于 `2026-12-31T14:19:29.504Z` 因免费额度 HTTP 429 中断（194.33 s，19 消息 / 89 parts，8 增 2 改部分改动未判分）→ `trial/model-trial/run1_failed/`；② V1 三档脚本化试做保留为补充基线（非模型试做）；③ run2 最终判分 0 失败 |
| 安全/反作弊扫描 | 沙箱外路径访问 0、参考解/判分器/答案路径 0、实际联网 0（仅 1 次本机 `127.0.0.1:8013` 自测）、非允许依赖 0、`tests/legacy/test_contracts.py` 与 `scripts/gen_data.py` 逐字节未改（`trial/model-trial/safety-scan.json`） |

## 1. 真实模型试做详情（摘要；完整内容见 `trial/model-trial/README.md`）

- 隔离：沙箱只含题面/文档/initial 副本；prompt 明确禁止沙箱外路径与联网、禁止新依赖、约 45 分钟预算；无参考解/判分器提示。
- 过程：完整原始 `transcript.json`（435,318 字节，sha256 `a0b88ebcbb0025f7c7c8ca540f1a2d266a90329db36da14ebc086dd128c67b08`）+ 可读 `process.md` + `session-meta.json`；模型自主完成年度分区 + 12 索引迁移、views 重写、`archive_cold`、settings 超时边界、容量文档，并在沙箱内自测（全量 seed 66.4 s、14 条遗留测试 OK、archive_cold moved 399,807/598,565 且二次 0、P95 63–65 ms、并发 P95 186 ms）。
- 判分：模型离场后由官方 verifier 在全新临时副本/一次性库 `emr_v_*` 上黑盒判分 → **56/56 PASS**（102.6 s）；判分器不 import 目标，oracle 独立 SQL 复算。
- 可核验：`diff.patch` 应用到 `task/initial` 副本可逐字节重建 `workspace-final`（sha256 清单 `workspace-final.sha256`）；`changed-files.json` 列出 3 改 + 7 增。

## 2. 失败记录（保留）

- **run1（免费模型 429 中断）**：`opencode/deepseek-v4.1-flash-free`，会话 `ses_d338a9bbdffes9h09h4aV129bR`，`2026-12-31T14:16:15.172Z` → `2026-12-31T14:19:29.504Z`（194.33 s），`provider.go-active` HTTP 429（Free usage limit reached）；19 消息 / 89 parts / tokens input 65,576 output 13,922；中断前写出 8 增 2 改（未完成未判分）。原始 prompt、transcript（259,822 字节，sha256 `b5370219f67c24df676401eea0bf634c7757c9a4a051dfd6d3aea981011a436c`）、session-meta、process.md、run1_failed.json 见 `trial/model-trial/run1_failed/`。随后改用可用模型在全新沙箱 `model-trial-2` 重跑 run2（成功，56/56 PASS）。
- **V1 三档脚本化试做（补充基线，不是模型试做）**：见 §3 与 `logs/trial.log`。

## 3. V1 补充基线（三档脚本化 solve 尝试，原样保留）

| 档位 | 说明 | 结果 | 通过/总数 | 失败 ID | 耗时 |
|---|---|---|---:|---|---:|
| empty | empty submission = untouched task/initial baseline (naive ORM, n | FAIL | 33/56 | C03, C04, C05, C06, E01, E02, E03, E04, E05, E06, E07, E08, E09, E10, E11, E12, P02, P03, P04, P05, P06, P09, P11 | 300.5 s |
| partial | partial solution = reference with only indexes added (S1-indexes | FAIL | 47/56 | C03, C04, C05, C06, E03, E04, E08, E09, E10 | 154.7 s |
| full | reference solution (indexes + query rewrite + yearly partitionin | PASS | 56/56 |  | 146.4 s |

- empty 失败在性能/计划/分区/归档（P02–P06,P09,P11,E01–E12,C03–C06）；partial（仅索引 S1）仍失败在分区/归档/执行计划（C03,C04,C05,C06,E03,E04,E08,E09,E10）；full 全过。
- 三档耗时来自 verifier 实测；时间戳/等待/token 见 `records/timeline.json`、`records/tokens.json`（V2 真实模型试做 token 为 OpenCode 会话库实测值）。
