# 实测基准（#17039 EMR 性能与容量工程）

全部数字来自本机真实运行（Windows 11 原生、PostgreSQL 16.10、Django 5.2.20、psycopg 3.3.11、`log_statement=all`；无 Docker/make）。
原始日志：`logs/verifier-reference.log`、`logs/verifier-starter.log`、`logs/bench.log`、`logs/discrimination.log`、`logs/mutation.log`、`logs/trial.log`、`logs/clean-repro.log`；报告：`verifier/report.json`、`verifier/starter-report.json`、`verifier/discrimination-report.json`、`verifier/mutation-report.json`。

## 1. 判分结果

| 目标 | 结果 | 分组（G/P/E/C/R/S） | 耗时 |
|---|---|---|---:|
| `solution/reference` | **56/56 PASS** | G12/12 · P12/12 · E12/12 · C6/6 · R8/8 · S6/6 | 146.4 s（其中全量 seed 97.4 s） |
| `task/initial`（空提交/未改造） | **33/56 FAIL**（23 项设计内失败） | G12/12 · P5/12 · E0/12 · C2/6 · R8/8 · S6/6 | 300.5 s |
| ALT（第二套正确实现：raw SQL 视图层） | **56/56 PASS** | 全组通过 | 见 discrimination-report |
| S1–S8（偷懒/不完整变体） | **全部 FAIL 且命中 must_fail** | — | 见 discrimination-report |
| M01–M12（逻辑变异体） | **12/12 killed**（小规模快速判分模式） | — | 见 mutation-report |

initial 的 23 项设计内失败：`P02 P03 P04 P05 P06 P09 P11` + `E01–E12` + `C03 C04 C05 C06`。

## 2. 性能前后对比（全量：100k 患者 / 1M 就诊 / 1.5M 检验，5 预热 + 20 采样，P95，单并发）

| 接口 | initial P95 | reference P95 | 预算 | 参考解余量 |
|---|---:|---:|---:|---|
| `/healthz` | 15.7 ms | 15.8 ms | ≤ 50 ms | 3.2× |
| `/api/visits?patient_id=…&page=1&page_size=20` | 290.7 ms | 86.0 ms | ≤ 180 ms | 2.1× |
| `/api/visits/<id>` | 223.9 ms | 94.5 ms | ≤ 150 ms | 1.6× |
| `/api/labs?year=2025&test_code=HGB&page=1&page_size=20` | 336.3 ms | 95.7 ms | ≤ 180 ms | 1.9× |
| `/api/labs/abnormal?year=2025&limit=50` | 201.7 ms | 80.2 ms | ≤ 150 ms | 1.9× |
| `/api/patients/<id>/summary` | 2139.7 ms | 97.1 ms | ≤ 150 ms | 1.5× |
| `POST /api/visits` | 83.0 ms | 79.5 ms | ≤ 150 ms | 1.9× |
| 首个请求（冷） | 263.8 ms | 65.2 ms | ≤ 600 ms | 9.2× |
| `visits` page_size=100 | 324.3 ms | 91.0 ms | ≤ 260 ms | 2.9× |
| `abnormal limit=200`（无 year） | 203.6 ms | 92.5 ms | ≤ 220 ms | 2.4× |
| 并发混合（8 线程×30 请求=240） | 错误 0，P95 15664.1 ms（整轮 89.4 s） | 错误 0，P95 **263.9 ms**（整轮 7.3 s） | 错误 0，P95 ≤ 400 ms | 1.5× |

## 3. 数据规模、迁移与容量

- 全量 seed：initial 39.0 s / reference 97.4 s（COPY，含 12 索引维护）；数据库大小 initial **289 MB** → reference **849 MB**（+索引/分区/归档表）。
- 参考解迁移：`0001 → 0002 → 0003` 在空库 < 2 s；在已 seed 的小规模库上升级 1.1 s 且行数/最大 id 保持；`migrate --check` 无待应用迁移。
- `archive_cold --before-year 2024`：全量库搬迁 2021–2023 年 399,807 就诊与 598,565 检验，在线行数精确减少，二次运行 moved=0（幂等）。
- 执行计划：12 条典型查询计划零 Seq Scan（`patients`/`visits`/`lab_results*`）；`visits_2025` / `lab_results_2025` 单分区裁剪；索引目录 9/10 模式匹配（阈值 ≥8）。
- 遗留契约：initial 与 reference 均 `Ran 14 tests ... OK`。
- Node/工具：`scripts/gen_data.py --check` 确定性摘要 OK；`scripts/bench.py` 可复跑。

## 4. 边界（如实披露）

- 造题机无 Docker/make/Harbor 运行器：`Dockerfile`/`docker-compose.yml`/`Makefile`/`solve.sh`/`test.sh` 仅静态提供，未执行。
- `records/views.py` 的参考解保持 `CONN_MAX_AGE=0`：runserver 线程模型下长连接会耗尽 `max_connections`（实测并发 300+ 请求时出现 500；生产应使用 PgBouncer/有界 worker，见 `docs/CAPACITY.md`）。
- 变异测试为加速采用 `EMR_VERIFY_SCALE=small`（10k/100k 行级的同 schema 数据），变异体均为逻辑/契约缺陷；性能/索引/分区类缺陷由判别变体 S1/S3/S5 在全量数据下覆盖。

## 5. 独立模型试做（rework v2，全部实测）

- **run2（主记录）**：`opencode-go/deepseek-v4.1-flash#max`，全新 OpenCode 会话 `ses_d338648f5ffe5h703FGl6gghdk`，沙箱 `trials/17039/model-trial-2`（仅题面/文档/initial 副本，无参考解/判分器）。2026-12-31T14:20:58.508Z → 2026-12-31T14:31:05.238Z（606.73 s），38 消息 / 95 parts / 58 次工具调用；tokens（会话库实测）input 257,840 / output 22,816 / reasoning 39,946 / cache_read 1,777,408。
- 模型改动 10 文件（3 改 + 7 增，+491/−65），最终 workspace 31 文件；模型离场后官方判分器判分：**56/56 PASS**（102.6 s，seed 68.5 s；G12/P12/E12/C6/R8/S6）。
- **run1（失败记录）**：免费模型 `opencode/deepseek-v4.1-flash-free` 在 2026-12-31T14:19:29.504Z 因 HTTP 429 免费额度中断（194.33 s），部分改动保留，未判分；记录见 `trial/model-trial/run1_failed/`。
- 反作弊扫描：沙箱外访问 0、禁用路径 0、联网 0（1 次本机自测）、非允许依赖 0、遗留契约与 `gen_data.py` 逐字节未改；详见 `trial/model-trial/README.md` 与 `safety-scan.json`。
