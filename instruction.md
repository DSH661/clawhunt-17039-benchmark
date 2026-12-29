# Harbor 任务指令（#17039 EMR 病历调阅性能与容量工程）

你的工作区（默认 `/workspace`）是 EMR 病历调阅平台的 **initial 基线**（Django 5.2 + psycopg 3 + PostgreSQL 16，已带缺陷/性能瓶颈）。

目标：在**不破坏既有 HTTP API 契约与 14 条遗留契约测试**的前提下，完成性能与容量改造，使独立 verifier 的 56 项检查全部通过（目标 56/56）：

1. 阅读 `task/TASK.md`、`task/docs/BASELINE.md`、`task/docs/CAPACITY.md`、`task/docs/repro.md`，理解 8 个 API、数据规模（10 万患者 / 100 万就诊 / 150 万检验）与 P95 SLO 预算、执行计划约束、归档语义。
2. 复现基线：`manage.py migrate` → `scripts/seed.py`（默认全量）→ `manage.py test tests.legacy` → `scripts/bench.py`。
3. 完成改造：复合/部分索引、消除 N+1、查询重写、`visits`/`lab_results` 按年份 RANGE 分区（2021..2026 + default）、`visits_archive`/`lab_results_archive` 与 `manage.py archive_cold --before-year Y`、连接/超时与容量建议。允许任意 ORM/原生 SQL/迁移/MV/设置实现，但不得修改契约测试、不得硬编码返回、不得伪造数据。
4. 自检命令（在包根或工作区）：
   - `python verifier/run_verifier.py --target <workspace> --out verifier/report.json`（56/56 PASS）
   - `python verifier/run_verifier.py --target task/initial --out verifier/starter-report.json`（FAIL，预期 33/56）
   - `python verifier/check_discrimination.py`（ALT PASS；S1–S8 FAIL 命中 must_fail）
   - `python tools/mutate_tests.py`（12 变异体 killed）
   - `python tools/check_package.py --no-write`（4/4 parts present + manifest ok）

约束：离线环境、无外部服务/凭证；PostgreSQL 16 原生实例通过 `EMR_DB_HOST/PORT/USER/PASSWORD/NAME` 配置；Verdict 以 `tests/test.sh`（调用 `verifier/run_verifier.py --target ${TARGET:-/workspace}`）为准。
