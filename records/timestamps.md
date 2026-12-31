# 时间戳记录（timestamps）

| 阶段 | 完成时间 (UTC) | 距上一阶段 (s) | 说明 |
|---|---|---:|---|
| M1_initial | 2026-12-29T14:22:35Z | 0.0 | initial 项目（models/views/scripts/tests）完成并 14 遗留测试通过 |
| M1_docs | 2026-12-29T16:23:55Z | 7280.2 | TASK.md / BASELINE.md / CAPACITY.md / repro.md |
| M2_reference | 2026-12-29T14:37:41Z | -6374.3 | reference 视图重写 + 迁移 0002 索引 |
| M3_partition_archive | 2026-12-29T14:47:14Z | 573.0 | 迁移 0003 分区/归档表 + archive_cold |
| V_reference | 2026-12-29T16:22:06Z | 5691.9 | verifier full 参考解 56/56 PASS |
| V_starter | 2026-12-29T16:22:06Z | 0.0 | verifier full 初始态 33/56 FAIL |
| V_discrimination | 2026-12-29T16:22:06Z | -0.0 | 9 变体判别 ALL OK（ALT PASS, S1–S8 FAIL） |
| V_mutation | 2026-12-29T16:22:06Z | 0.0 | 12 逻辑变异体 12/12 killed |
| V_trial | 2026-12-29T16:24:02Z | 115.6 | 三档试做记录（empty/partial/full） |
| V_milestones | 2026-12-29T16:18:50Z | -311.3 | 5 个里程碑检查点 |
| V_clean_repro | 2026-12-29T16:22:46Z | 235.7 | clean-repro 全新目录复跑 OK |

## 有意等待（秒）
- runserver cold start wait (Bash/HTTP poll)：**0.4 s**（verifier setup）
- seed full reference (COPY 2.5M rows with 12 indexes + partitions)：**97.4 s**（verifier report seed_seconds）
- seed full initial (COPY without indexes)：**39.0 s**（starter-report seed_seconds）
- concurrent mixed load 8 workers x 30 requests：**7.3 s**（P08 evidence）
- archive_cold --before-year 2024 (full data, atomic copy+delete)：**15.2 s**（C group elapsed (C01–C06 incl. 80 writes + 2 archive runs)）
- discrimination suite sequential 9 variants：**1246.9 s**（sum of the 9 final full-scale variant runs (ALT 145.5 + S1 155.0 + S2 148.1 + S3 96.9 + S4 151.8 + S5 141.5 + S6 131.3 + S7 130.8 + S8 146.0)）
- mutation suite 12 mutants (small-scale verifier)：**445.5 s**（tools/mutate_tests.py (12 mutants at EMR_VERIFY_SCALE=small, incl. M04 rerun)）

总墙钟（首个阶段到打包完成）：7210.8 秒（2.00 小时）。

## V2 真实模型试做（rework 修订）时间戳（UTC）

| 阶段 | 开始（UTC） | 完成（UTC） | 耗时 | 说明 |
|---|---|---|---:|---|
| S12 独立模型试做 run1（失败记录） | 2026-12-31T14:16:15.172Z | 2026-12-31T14:19:29.504Z | 194.33 s | 免费模型 opencode/deepseek-v4.1-flash-free，HTTP 429 配额中断；8 增 2 改部分改动保留，未判分 |
| S13 独立模型试做 run2（主记录） | 2026-12-31T14:20:58.508Z | 2026-12-31T14:31:05.238Z | 606.73 s | 新会话沙箱 model-trial-2，opencode-go/deepseek-v4.1-flash#max，38 消息 / 95 parts / 58 次工具调用 |
| S14 模型最终 workspace 独立判分 | 2026-12-31T14:32:03Z | 2026-12-31T14:34:46Z | 102.6 s | 官方 verifier 56/56 PASS（seed 68.5 s） |
