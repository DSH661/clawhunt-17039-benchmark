# 基线实测（initial workspace，原生 PostgreSQL 16.10）

环境：Windows 11 x64、Python 3.12.10、Django 5.2.20、psycopg 3.3.11、PostgreSQL 16.10（127.0.0.1，trust，`log_statement=all`）。
数据：固定种子 20260227，100,000 患者 / 1,000,000 就诊 / 1,500,000 检验结果（`scripts/seed.py`，COPY 39.0 s；数据库 289 MB）。
迁移：仅 `0001_initial`（除主键/唯一约束外**没有任何二级索引**；`visits`、`lab_results` 为普通表）。

## 1. 性能基线（5 预热 + 20 采样，P95，单并发）

| 接口 | 基线 P95 | 目标 | 主要根因 |
|---|---:|---:|---|
| `/healthz` | 15.7 ms | ≤50 ms | — |
| `/api/visits?patient_id=…&page=1&page_size=20` | 290.7 ms | ≤180 ms | `visits` 无 `(patient_id, visit_date)` 索引 → 全表扫描；`count(*)` 全表；`_visit_item` 逐行 `Patient.objects.get`（N+1，20 次额外查询） |
| `/api/visits/<id>` | 223.9 ms | ≤150 ms | 读取该患者**全部**检验结果后在 Python 过滤（`lab_results.patient_id` 无索引 → 150 万行扫描） |
| `/api/labs?year=2025&test_code=HGB&page=1&page_size=20` | 336.3 ms | ≤180 ms | `lab_results` 无 `(result_year, test_code, result_at)` 索引 → 全表扫描 + 排序 |
| `/api/labs/abnormal?year=2025&limit=50` | 201.7 ms | ≤150 ms | 无 `flag <> 'N'` 部分索引 → 全表扫描 + 排序 |
| `/api/patients/<id>/summary` | 2139.7 ms | ≤150 ms | 对每次就诊执行 `LabResult.objects.filter(visit_id=v.id)`（`visit_id` 无索引 → 每就诊 150 万行扫描，平均 ~10 次就诊） |
| `POST /api/visits` | 83.0 ms | ≤150 ms | 单行 ORM 写入，满足 |

8 并发混合负载（verifier P08/P09，8 线程 × 30 请求 = 240）：错误率 0，P95 **15664.1 ms**（整轮 89.4 s）；早前 `scripts/bench.py --threads 8 --samples 24` 单接口 P95：`visits_list` 1251 ms、`visit_detail` 795 ms、`labs_filter` 1182 ms、`labs_abnormal` 745 ms、`patient_summary` 6080 ms。

## 2. 基线与数据库结构缺口

- 无分区：`visits` / `lab_results` 为普通大表；年份过滤无法做分区裁剪。
- 无归档：2021–2023 年的冷数据（约 40% 就诊、40% 检验）与热数据混存，索引与缓存效率低。
- N+1 与 Python 端过滤：`views.py` 中 `_visit_item` 逐行取患者；`visit_detail` 取整患者检验后在 Python 过滤；`summary` 逐就诊查检验。
- 连接配置：`CONN_MAX_AGE=0`、无 `statement_timeout`（基线 `settings.py` 保持保守默认；runserver 为每请求新建线程，不能盲目开启长 `CONN_MAX_AGE`，见 `CAPACITY.md`）。

## 3. 基线判分结果

`python verifier/run_verifier.py --target task/initial --out verifier/starter-report.json`：
**33/56 PASS（FAIL）**——失败集（23 项）：
`P02 P03 P04 P05 P06 P09 P11`（性能超预算 / 并发混合超预算）、
`E01–E12`（无索引 / 无分区 / 无归档表 / 计划全部 Seq Scan）、
`C03 C04 C05 C06`（无分区路由 / 无归档命令 / 归档后行为）。
通过的 33 项为功能正确性（G01–G12）、基础契约（R01–R08）、遗留测试与基础性能（P01 P07 P08 P10 P12、C01 C02、S01–S06）——说明初始实现「功能对、性能与容量不达标」，正是本题的改造起点。

## 4. 遗留契约测试

`python manage.py test tests.legacy -v 1` → `Ran 14 tests ... OK`（initial 与 reference 均通过）。
