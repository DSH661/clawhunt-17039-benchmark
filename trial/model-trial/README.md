# 独立模型试做记录（rework v2）— #17039 / #08026《EMR 病历调阅性能与容量工程》

> 对应验收标准 5「交付前完成一次模型试做与反作弊审计并附记录」。
> 本目录是 V2 修订交付物：针对 V1 复核意见「脚本测试无法替代投标约定的真实模型试做」，
> 在**授权隔离沙箱**中真实完成了独立 LLM 模型试做（模型版本、完整原始 transcript、真实过程、可核验产物、独立判分记录与全部失败记录均已保留）。
> 机器可读摘要：`session-meta.json`、`transcript-manifest.json`、`changed-files.json`、`verifier-report.json`、`safety-scan.json`；run1 失败记录见 `run1_failed/`。

## 1. 结论速览（全部实测，非估算）

| 项目 | 实测值 |
|---|---|
| 试做模型（run2，主记录） | `opencode-go/deepseek-v4.1-flash`（provider `opencode-go`，variant `max`） |
| 运行器 / 智能体 | OpenCode `2.7.0`，agent `build`；独立新会话 `ses_d338648f5ffe5h703FGl6gghdk`（新上下文，无历史对话/答案提示） |
| 授权沙箱 | `C:\Users\17893\AppData\Local\Temp\opencode\trials\17039\model-trial-2`（仅含 instruction.md、task/TASK.md、task/docs/{BASELINE,CAPACITY,repro}.md、workspace/ = task/initial 副本 24 文件；**无** solution/、verifier/、oracle、报告、其他 build 产物） |
| 开始 / 进入 idle（UTC） | `2026-12-31T14:20:58.508Z` → `2026-12-31T14:31:05.238Z`（606.73 s，约 10 分 7 秒；`idle_outcome=succeeded`） |
| 真实过程规模 | 38 条消息、95 个 part、**58 次工具调用**（{"read": 2, "shell": 26, "ctx_search": 3, "ctx_execute": 8, "write": 14, "edit": 5}） |
| Token（OpenCode 会话库原始值） | input **257,840** / output **22,816** / reasoning **39,946** / cache_read **1,777,408** / cache_write 0；cost 0.0（按会话库原值记录） |
| 模型改动 | **10 个文件**（3 改 + 7 增），+491 / −65 行；最终 workspace 31 文件（24 基线 + 7 新增） |
| 独立判分（模型离场后） | 官方 `verifier/run_verifier.py --target trial/model-trial/workspace-final`：**TOTAL 56/56 passed, 0 failed → PASS**（G12 / P12 / E12 / C6 / R8 / S6；102.6 s，其中全量 seed 68.5 s） |
| 失败记录（全部保留） | ① run1（免费模型 `opencode/deepseek-v4.1-flash-free`）在 2026-12-31T14:19:29.504Z 因免费额度 HTTP 429 中断（194.33 s，19 消息/89 parts，留下 8 增 2 改的部分改动），完整保留于 `run1_failed/`；② 原 V1 三档脚本化试做保留为补充基线（非模型试做，empty 33/56 FAIL / partial 47/56 FAIL / full 56/56 PASS）；③ 最终判分 0 失败 |
| 安全/反作弊扫描 | 沙箱外路径访问 **0**、访问参考解/判分器/答案路径 **0**、实际联网 **0**（仅 1 次本机 `127.0.0.1:8013` 自测，记为 `local_http_selftests`）、非允许第三方依赖 **0**、`tests/legacy/test_contracts.py` 与 `scripts/gen_data.py` 逐字节未改（见 `safety-scan.json`） |

> 评分高低不影响本记录的有效性：独立模型只凭题面与 initial workspace 在沙箱中自主完成，随后由独立判分器事后评分；本次结果为 56/56 PASS，且失败尝试（run1 429）如实保留。

## 2. 授权环境与隔离

- **沙箱初始内容**：`instruction.md`、`task/TASK.md`、`task/docs/BASELINE.md`、`task/docs/CAPACITY.md`、`task/docs/repro.md`、`workspace/`（= `task/initial/` 逐字节副本，24 文件，git 基线 commit `19945a1`）。
- **沙箱中不存在**：`solution/`、`verifier/`（含 `oracle.py`、报告）、`trial/`、`audit/`、`milestones/`、任何其他订单或 build 产物。
- **运行环境**：Windows 11 x64；Python 3.12.10（venv：Django 5.2.20 / psycopg 3.3.11）；PostgreSQL 16.10 `127.0.0.1:54330`（trust；试做专用库 `emr_trial`）。判分阶段由官方 verifier 另建一次性库 `emr_v_*` 并在临时副本上运行目标自身 `migrate` + `seed.py` + `runserver`，与试做库隔离。
- **限制（已写入 `prompt.txt` 原文）**：只读写沙箱内文件；禁止沙箱外路径与联网；仅用 Django 5.2 / psycopg 3 + 标准库；不得修改 `tests/legacy/test_contracts.py` 与 `scripts/gen_data.py` 固定种子；时间预算约 45 分钟；接近预算收尾。
- **解题者可见信息**：`prompt.txt` 只给任务说明、沙箱路径、Python/PostgreSQL 连接方式与限制，没有任何参考解提示或判分检查项。

## 3. 真实过程

- **完整原始记录**：`transcript.json`（435,318 字节，sha256 `a0b88ebcbb0025f7c7c8ca540f1a2d266a90329db36da14ebc086dd128c67b08`；含每条消息/part 的时间戳、模型、token、工具输入输出与推理文本；由 `~/.local/share/opencode/opencode.db` 只读导出）。
- **可读过程**：`process.md`（由 transcript 生成，含逐轮用户/助手/工具调用摘要）；机器摘要 `session-meta.json`。
- **模型实际完成的工作**（从 transcript 与最终总结核实）：
  - 新增 `records/migrations/0002_partition_archive_indexes.py`：`visits` 按 `RANGE(visit_year)`、`lab_results` 按 `RANGE(result_year)` 年度分区（2021–2026 + `*_default`）、12 个复合/覆盖/部分索引（`WHERE flag <> 'N'`）、`visits_archive` / `lab_results_archive` 归档表与序列处理；
  - 重写 `records/views.py`：JOIN 消除 N+1、详情按 `visit_id` 取检验、摘要 5 条索引友好聚合 SQL、保留 8 个 API 字段/排序/校验/错误信封；
  - 新增 `records/management/commands/archive_cold.py`：单事务 REPEATABLE READ 先复制后删除、幂等（二次 moved=0）、输出 JSON 摘要；
  - `emr_site/settings.py`：保持 `CONN_MAX_AGE=0`，增加 `statement_timeout=5000` 与 `application_name=emr_api`，`EMR_DEBUG` 默认 0；
  - `scripts/seed.py`（允许修改，默认规模不变）：TRUNCATE 额外清空归档表；COPY+ANALYZE 后执行 `VACUUM (ANALYZE)`；
  - 新增 `docs/BASELINE.md`、`docs/CAPACITY.md`、`docs/repro.md`。
  - 自测（模型自己的沙箱内自测）：`manage.py migrate`、全量 `seed.py`（100000/1000000/1500000，66.4 s）、`manage.py test tests.legacy`（14 tests OK）、`manage.py check`、`makemigrations --check`、`gen_data.py --check`、`archive_cold --before-year 2024`（moved 399,807 / 598,565，二次 0）、单并发 P95（healthz 16 ms / 各接口 63–65 ms）、8 线程混合 P95 186 ms、EXPLAIN 裁剪与索引检查。
- `changed-files.json` / `diff.patch` / `workspace-final.sha256`：模型最终 workspace 相对基线的精确改动（10 文件，+491/−65）与 31 个最终文件的 sha256；`diff.patch` 可 `git apply` 到 `task/initial` 副本逐字节重建 `workspace-final`。

## 4. 独立判分（模型离场后）

```powershell
# 1) 用 task/initial 副本 + diff.patch 重建模型最终 workspace（sha256 与 workspace-final.sha256 一致）
# 2) 运行官方独立判分器（全新临时副本 + 一次性库 emr_v_*，不 import 目标代码）：
python verifier\run_verifier.py --target trial\model-trial\workspace-final --out verifier\model-trial-report.json
```
- 结果：**56/56 PASS**（`overall=PASS`，102.6 s，seed 68.5 s；G 12/12、P 12/12、E 12/12、C 6/6、R 8/8、S 6/6）。
- 原始判分输出：`logs/model-trial.log`；报告：`verifier-report.json` 与 `verifier/model-trial-report.json`。

## 5. 失败记录（保留）

1. **run1（免费模型额度中断）**：`opencode/deepseek-v4.1-flash-free` 会话 `ses_d338a9bbdffes9h09h4aV129bR` 于 2026-12-31T14:16:15.172Z 开始，2026-12-31T14:19:29.504Z 因 `provider.go-active` HTTP 429（Free usage limit reached）中断（194.33 s，19 消息 / 89 parts，tokens input 65,576 / output 13,922 / reasoning 17,351 / cache_read 513,536）。中断前已写出 8 个新增 + 2 个修改文件（未完成、未判分），完整记录保留于 `run1_failed/`（prompt、transcript、session-meta、process.md、run1_failed.json），原始输出 `logs/model-trial-run1-failed.log`。
2. **V1 三档脚本化试做（补充基线，非模型试做）**：empty 33/56 FAIL、partial（仅索引 S1）47/56 FAIL、full 56/56 PASS，保留于 `trial/trial.json` 与 `logs/trial.log`。
3. **run2 内部**：模型在 58 次工具调用中经历的自测/迭代（含失败重试）均完整保留在 `transcript.json`，未做删改；最终独立判分 0 失败。

## 6. 安全 / 反作弊扫描

- 扫描脚本：`scan_transcript.py`（对应 `safety-scan.json`）；对 transcript 中每个工具调用的路径、命令、写入内容逐条静态扫描：
  - 沙箱外路径访问：**0**；参考解 / 判分器 / oracle / 报告 / 其他 build 产物 / 凭证路径命中：**0**；
  - 实际联网：**0**；本机 HTTP 自测：**1**（模型自写的 bench 脚本访问它自己启动的 `http://127.0.0.1:8013`）；
  - 非允许第三方依赖 import：**0**；`requirements.txt` 未改；
  - `tests/legacy/test_contracts.py` sha256 与包内 initial 一致（`33b53675a7ad3f8ebdae838c3197303f05d994011a0af58d0d8edfc223c0d13e`，legacy_unchanged=True）；`scripts/gen_data.py` 逐字节未改；
  - `scripts/seed.py` 允许修改（题面仅禁止缩小默认全量规模）：已核对默认规模 100000/1000000/1500000 与 `gen_data.SEED` 保持不变（`frozen_ok=True`），改动仅为 TRUNCATE 含归档表 + `VACUUM (ANALYZE)`。
- 判分器独立性：判分在模型离场后于全新临时副本/一次性库运行，官方 verifier 不 import 目标实现、oracle 独立 SQL 复算、零容差对比。
