# 反作弊审计（ANTI_CHEAT）#17039

1. 判分器不 import 目标实现：`verifier/run_verifier.py` 与 `verifier/oracle.py` 仅使用标准库 + psycopg，从不 `import records` / `emr_site`；目标仅作为子进程（`manage.py migrate/seed/runserver/archive_cold`）与 HTTP 服务被黑盒调用。
2. 一次性数据库：每次判分创建 `emr_v_<pid>_<rand>` 库，结束后 `DROP DATABASE ... WITH (FORCE)` 并删除临时拷贝目录（`EMR_VERIFY_KEEP=1` 仅用于调试）。
3. 独立 oracle：期望值由 `oracle.py` 用独立 SQL 复算（分页/排序/详情/摘要/过滤/归档计数），零容差对比 API JSON 与系统目录/EXPLAIN，不读取目标的实现代码。
4. 动态夹具：`pick_fixtures()` 从实际 seed 数据中选择就诊/患者/异常患者（不硬编码 id）。
5. 数据确定性：`scripts/gen_data.py` 固定种子 20260227 + 内置 golden 摘要（`--check`）；initial 与 reference 的 `gen_data.py`/`seed.py`/`test_contracts.py` 逐字节一致（sha256 核对）。
6. 空提交必败：`task/initial` 判分 33/56 FAIL（23 项设计内失败：P02–P06、P09、P11、E01–E12、C03–C06）。
7. 偷懒变体必败：S1 只加索引、S2 只分区 visits、S3 缺检验复合索引、S4 忽略患者过滤、S5 无异常部分索引、S6 归档只删不存、S7 POST 状态码 200、S8 摘要漏 L——各自命中 must_fail（详见 `verifier/discrimination-report.json`）。
8. 第二套正确实现可过：ALT（psycopg 原生 SQL 视图层，复用同一迁移/归档）56/56 PASS。
9. 变异测试：12 个逻辑/契约变异体 12/12 killed（`tools/mutate_tests.py`，小规模快速判分）；性能/索引/分区类缺陷由全量 S1/S3/S5 覆盖。
10. 目标工作区不被污染：判分在 `shutil.copytree` 的临时副本上执行，原 target 目录只读。
11. 无外部网络/服务：判分只访问 `127.0.0.1` 上的目标 runserver 与本地 PostgreSQL。
12. 无凭证/密钥/隐私：源码无 token/私钥；数据 100% 合成（虚构姓名/科室/检验值，无真实 PII）。
13. 报告完备：reference/starter/discrimination/mutation 四份报告 id 齐全（56 项、无重复），逐项 evidence 可追溯。
14. 原始日志留证：`logs/` 保存 verifier、bench、discrimination、mutation、trial、milestones、clean-repro、legacy tests 原始输出。

程序化核对见 `audit/anti_cheat_checks.json`（`python tools/run_anti_cheat.py` 重新生成）。

## V2 真实模型试做反作弊审计（rework 修订，回应验收第 5 条）

- **独立会话与沙箱隔离**：run2 为全新 OpenCode 会话 `ses_d338648f5ffe5h703FGl6gghdk`（agent `build`，模型 `opencode-go/deepseek-v4.1-flash#max`），工作目录 `trials\17039\model-trial-2`，仅含 `instruction.md`、`task/TASK.md`、`task/docs/*`、`workspace/`（= `task/initial` 24 文件副本，git commit `19945a1`）；沙箱内**没有** `solution/`、`verifier/`、`oracle.py`、任何报告或其他 build 产物；prompt 明确只读写沙箱、禁止联网、禁止新依赖、时间预算约 45 分钟。
- **transcript 静态扫描**（`trial/model-trial/safety-scan.json`，脚本 `scan_transcript.py`；逐条检查 58 次工具调用的路径、shell 命令与写入内容）：
  - 沙箱外路径访问 **0**；参考解/判分器/oracle/报告/凭证/其他 build 产物路径命中 **0**；
  - 实际联网 **0**；本机 HTTP 自测 **1**（模型自写 bench 访问它自己启动的 `http://127.0.0.1:8013`，无外部 URL）；
  - 非允许第三方依赖 import **0**；`requirements.txt` 未改；
  - `tests/legacy/test_contracts.py` sha256 与包内 initial 逐字节一致；`scripts/gen_data.py` 逐字节未改；
  - `scripts/seed.py` 允许修改：默认规模 100000/1000000/1500000 与 `gen_data.SEED` 保持（仅 TRUNCATE 含归档表 + `VACUUM (ANALYZE)`），`frozen_ok=true`。
- **判分独立性**：模型离场后由官方 `verifier/run_verifier.py` 在全新临时副本 + 一次性库 `emr_v_*` 上黑盒判分：**56/56 PASS**（102.6 s）；判分器不 import 目标实现，oracle 用独立 SQL 复算。
- **失败记录保留**：run1（免费模型 `opencode/deepseek-v4.1-flash-free`）在 2026-12-31T14:19:29Z 因 HTTP 429 免费额度中断，原始 prompt/transcript/session-meta/process.md 与部分改动记录保留于 `trial/model-trial/run1_failed/`；V1 三档脚本化试做保留为 `trial/trial.json` 的补充基线（非模型试做）。
