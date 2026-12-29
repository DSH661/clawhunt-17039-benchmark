# 任务说明：#17039《EMR 病历调阅性能与容量工程》（Harbor 超长程 · 医疗 EMR · 困难）

> 来源订单：ClawHunt #17039（`[客户代发] B4 性能与容量工程·医疗 EMR·困难·#08026`，平台托管 $104）。
> 本任务环境为 **Harbor** 格式：任务说明 + 可稳定复现环境 + 参考解 + 判分测试；另附里程碑拆解、依赖图、每阶段检查点、时间戳/等待/token 记录、模型试做与反作弊审计（见 `milestones/`、`records/`、`trial/`、`audit/`）。

## 1. 业务背景（虚构合成案例）

「仁和医疗」的电子病历（EMR）平台每天承载大量门诊病历调阅：医生打开患者病历列表、查看单次就诊详情与检验结果、查看患者摘要（就诊次数、最近就诊、异常检验计数）以及填写新就诊记录。系统上线后数据增长到 **10 万患者 / 100 万次就诊 / 150 万条检验结果**，接口开始出现秒级延迟与并发雪崩：
病历列表 290.7ms、病历详情 223.9ms、检验筛选 336.3ms、异常检验 201.7ms、患者摘要 **2.14 秒**（P95，单并发），8 并发混合负载下 P95 达 15.7 秒。数据库存在大量全表扫描、N+1 查询、无分区、无归档、无复合/部分索引。

你接手这个项目的**性能与容量工程**：在不破坏既有 API 契约与 14 条遗留契约测试的前提下，完成查询重写、索引设计、声明式分区与冷数据归档、连接/超时边界与容量规划，使系统满足下面的 SLO 与容量目标，并通过独立 verifier 的 56 项检查。

## 2. 既有系统与 API 契约（不可破坏）

前端/调用方依赖以下 JSON HTTP 接口（`task/initial/records/views.py` 为基线实现，响应字段与顺序语义必须保持完全一致）：

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/healthz` | 返回 `{"status":"ok"}` |
| GET | `/api/visits` | 病历分页列表。参数：`patient_id`(int≥1, 可选)、`year`(int, 可选，按 `visit_year` 精确匹配)、`page`(默认 1，≥1)、`page_size`(默认 20，1..100)、`order`(`desc` 默认 / `asc`)。响应 `{"items":[VisitItem...],"page":int,"page_size":int,"total":int}`。排序：`order=desc` 按 `(visit_date DESC, id DESC)`；`asc` 按 `(visit_date ASC, id ASC)` |
| POST | `/api/visits` | 新建就诊。JSON body：`patient_id`(int)、`visit_date`(`YYYY-MM-DD`，`visit_year = visit_date` 的年份)、`department`(1..48)、`doctor`(1..64)、`diagnosis_code`(1..24)、`note`(可选，≤500)。成功返回 **201** `{"visit": VisitItem}`；未知患者返回 404 `not_found`；字段非法返回 400 `invalid_parameter` |
| GET | `/api/visits/<id>` | 单次就诊详情：`{"visit": VisitItem, "labs": [LabItem...], "lab_count": int}`。`labs` 为该就诊的全部检验结果，按 `(result_at DESC, id DESC)` 排序；不存在返回 404 `not_found` |
| GET | `/api/labs` | 检验结果分页列表。参数：`year`(按 `result_year`)、`test_code`、`flag`(`N`/`H`/`L`，非法值 400)、`page`、`page_size`(1..100)。响应 `{"items":[LabItem...],"page","page_size","total"}`，按 `(result_at DESC, id DESC)` |
| GET | `/api/labs/abnormal` | 异常检验（`flag <> 'N'`）列表：参数 `year`(可选)、`limit`(默认 50，1..200)；响应 `{"items":[LabItem...],"count":int}`，按 `(result_at DESC, id DESC)` 取前 `limit` 条 |
| GET | `/api/patients/<id>/summary` | 患者摘要：`{"patient_id","mrn","name","visit_count","latest_visit_date"("YYYY-MM-DD"|null),"latest_visit_id"(int|null),"labs_count","abnormal_count","visits_by_year":{"YYYY":count,...}}`。`visits_by_year` 仅含有就诊的年份（升序数字字符串键）；不存在返回 404 `not_found` |
| GET | `/api/ops/boom` | 故意抛出服务端异常（500），用于错误路径检查（不得泄露 DEBUG 页面/堆栈） |
| 任意 | 未匹配路径 | 404 JSON `{"error":{"code":"not_found","message":"route not found"}}` |

字段定义：
- **VisitItem**：`id, patient_id, patient_name, mrn, visit_year, visit_date("YYYY-MM-DD"), department, doctor, diagnosis_code, note`
- **LabItem**：`id, visit_id, patient_id, result_year, test_code, value_num(number, 2 位小数数值), unit, flag, result_at("YYYY-MM-DD HH:MM:SS"，UTC)`
- **错误信封**：`{"error": {"code": "<code>", "message": "<message>"}}`，HTTP 状态与 code：`invalid_parameter`→400、`not_found`→404、`method_not_allowed`→405；Content-Type 为 `application/json`。

**参数校验**（与基线逐条一致）：`page/page_size/patient_id/year/limit` 非整数或越界 → 400 `invalid_parameter`；`order` 非法 → 400；`labs` 的 `flag` 不在 `N/H/L` → 400；POST 非 JSON/缺字段/日期非法/空部门或超长 → 400；`DELETE /api/visits`、`POST /healthz` → 405 `method_not_allowed`。

**14 条遗留契约测试**（`tests/legacy/test_contracts.py`）必须全部通过（基线已通过，参考解仍需通过）。

## 3. 环境与数据（可稳定复现）

- 技术栈：Python 3.12、Django 5.2.20、psycopg 3.3.11、PostgreSQL 16.10（原生实例，非 Docker）。
- 配置通过环境变量：`EMR_DB_HOST`(默认 127.0.0.1)、`EMR_DB_PORT`(默认 54329)、`EMR_DB_USER`(postgres)、`EMR_DB_PASSWORD`、`EMR_DB_NAME`、`EMR_SECRET_KEY`、`EMR_DEBUG`。
- 固定种子合成数据（`scripts/gen_data.py`，seed=20260227，全部为虚构姓名/合成数值，无真实患者/隐私/凭证）：**100,000 患者、1,000,000 就诊（年份 2021–2026，占比 8/14/18/20/20/20%）、1,500,000 检验结果**；`scripts/seed.py` 通过 PostgreSQL COPY 导入并 `ANALYZE`；`scripts/gen_data.py --check` 校验确定性摘要。
- `Dockerfile` / `docker-compose.yml` / `Makefile` 仅作参考；造题机无 Docker/make/Harbor 运行器，相关脚本仅静态检查，全部实测来自原生 PostgreSQL 16.10。

## 4. 阶段需求（三轮/多轮演进）

**第 1 轮（基线复现与容量评估）**：跑通迁移与全量 seed，复现基线瓶颈，输出 `docs/BASELINE.md` 与 `docs/CAPACITY.md`（数据量、增长率、存储估算、容量缺口）。
**第 2 轮（查询重写与索引）**：为热点路径建立复合/覆盖/部分索引（病历按患者+日期、按年份+日期；检验按就诊+时间、按年份+检验/标志+时间、按患者；异常检验部分索引 `WHERE flag <> 'N'`）；消除 N+1（`select_related`/`prefetch`/手写 SQL 均可）；患者摘要改为索引友好的聚合查询（不得再对每位就诊逐次扫描 `lab_results`）。
**第 3 轮（分区、归档与容量）**：
- `visits` 按 `RANGE(visit_year)`、`lab_results` 按 `RANGE(result_year)` 做**声明式分区**：年度分区 2021..2026 + `*_default`；新建写入按年份自动路由；按年份过滤的查询计划必须裁剪到单一年度分区；
- 建立归档表 `visits_archive` / `lab_results_archive`，提供管理命令 `python manage.py archive_cold --before-year Y`：把 `visit_year < Y` 的就诊与 `result_year < Y` 的检验结果**原子搬迁**到归档表（先复制再删除，可重复执行，第二次运行 moved=0），并打印一行 JSON 摘要（`before_year/visits_moved/labs_moved/visits_live/labs_live/visits_archive/labs_archive` 等）；归档后在线 API 仅暴露剩余在线数据（被归档就诊的详情返回 404，患者摘要只统计在线表）；
- 连接/超时边界（`statement_timeout` 等）与容量建议（autovacuum、未来 PgBouncer/只读副本等）写入 `docs/CAPACITY.md`。
**第 4 轮（回归与交付）**：14 条遗留测试 + 独立 verifier 56 项全过；生成可 `git apply` 到 `task/initial` 的 `solution/reference-solution.patch`（应用后与 `solution/reference/` 逐字节一致）；完成里程碑检查点、试做与反作弊审计记录。

> 注：`task/initial` 的 `records/views.py` 是**基线慢实现**（正确但慢）：`task/initial` 作为「空提交/未改造」必须被判分器判 FAIL（约 33/56，失败集为性能/索引/分区/归档相关 23 项）。参考解在 `solution/reference/`。

## 5. 性能与容量 SLO（verifier 实测口径）

原生 PostgreSQL 16.10 + `manage.py runserver --noreload`，全量数据（10 万/100 万/150 万），单并发 5 预热 + 20 采样取 P95：

| 接口/场景 | 预算（P95） | 基线实测（P95） |
|---|---|---|
| `GET /healthz` | ≤ 50 ms | 15.7 ms |
| `GET /api/visits?patient_id=…&page=1&page_size=20` | ≤ 180 ms | 290.7 ms |
| `GET /api/visits/<id>` | ≤ 150 ms | 223.9 ms |
| `GET /api/labs?year=2025&test_code=HGB&page=1&page_size=20` | ≤ 180 ms | 336.3 ms |
| `GET /api/labs/abnormal?year=2025&limit=50` | ≤ 150 ms | 201.7 ms |
| `GET /api/patients/<id>/summary` | ≤ 150 ms | 2139.7 ms |
| `POST /api/visits` | ≤ 150 ms | 83.0 ms |
| 并发混合负载：8 线程 × 30 请求（5 读 + 1 写循环） | 错误率 0，P95 ≤ 400 ms | 错误率 0，P95 15664.1 ms（整轮 89.4 s） |
| 首个请求（冷启动） | ≤ 600 ms | 263.8 ms |
| `GET /api/visits?patient_id=…&page_size=100` | ≤ 260 ms | 324.3 ms |
| `GET /api/labs/abnormal?limit=200`（无 year） | ≤ 220 ms | 203.6 ms |

**执行计划约束**（`EXPLAIN (FORMAT JSON)`）：
- 12 条典型查询计划中，对 `patients` / `visits` / `lab_results`（含分区子表）**不得出现 Seq Scan**；
- 按年份过滤的 `visits` 计划只能触及 `visits_<year>` 单个分区；`lab_results` 同理（`lab_results_<year>`）；
- 归档迁移、分区路由与索引必须真实存在于 PostgreSQL 系统目录中（非注释/非 mock）。

## 6. 允许 / 禁止

- **允许**：任意 Django ORM / 原生 SQL / psycopg / 迁移 / 管理命令 / 设置调整（`CONN_MAX_AGE`、`statement_timeout` 等）；修改 `records/views.py`、新增迁移与模块；重命名索引（verifier 只检查执行计划与索引特征，不绑定具体索引名）。
- **禁止**：修改 `tests/legacy/test_contracts.py` 或删改契约测试来「过关」；硬编码返回或跳过真实数据库；把数据/索引/分区做成假文件；引入外部服务/网络依赖（判分环境离线）；修改 `scripts/gen_data.py` 的固定种子与数据分布（`gen_data.py --check` 必须仍通过）；在 `scripts/seed.py` 中减少默认全量规模；泄露 DEBUG 堆栈页。

## 7. 交付物（Harbor 布局）

```
task.toml  instruction.md  environment/Dockerfile  solution/solve.sh  tests/test.sh
task/TASK.md  task/docs/{BASELINE,CAPACITY,repro}.md  task/initial/…
solution/{reference/,reference-solution.patch,DESIGN.md,BENCHMARKS.md}
verifier/{run_verifier.py,oracle.py,check_discrimination.py,variants/,report.json,starter-report.json,discrimination-report.json,evidence/}
milestones/{milestones.md,milestones.json,checkpoints/}
trial/  audit/  records/  tools/  logs/  README.md  LICENSE  SOURCES.md  THIRD-PARTY.md  UNIQUENESS.md  rubric.md  rubric.json  MANIFEST.sha256
```

**判分入口**（Harbor `tests/test.sh` 默认目标 `/workspace`；造题机原生命令）：
```powershell
python verifier\run_verifier.py --target solution\reference --out verifier\report.json   # 期望 56/56 PASS
python verifier\run_verifier.py --target task\initial      --out verifier\starter-report.json # 期望 FAIL（33/56）
python verifier\check_discrimination.py   # ALT 56/56 PASS；S1–S8 全部 FAIL 且命中 must_fail
python tools\mutate_tests.py              # 12 个逻辑变异体全部 killed
python tools\check_package.py --no-write  # 4/4 parts present + manifest ok
```
