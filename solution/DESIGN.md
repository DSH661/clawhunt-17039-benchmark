# 参考解设计说明（#17039《EMR 病历调阅性能与容量工程》）

参考解位于 `solution/reference/`，相对 `task/initial/` 共改动/新增 **7 个文件**（见 `reference-solution.patch`，19,011 字节，`git apply` 后与参考解逐字节一致）：
`records/views.py`（查询重写）、`records/migrations/0002_perf_indexes.py`（索引）、`records/migrations/0003_partition_archive.py`（分区 + 归档表 + 索引重建）、`records/management/__init__.py`、`records/management/commands/__init__.py`、`records/management/commands/archive_cold.py`（冷归档命令）、`emr_site/settings.py`（statement_timeout / application_name）。核心原则：**保持 HTTP 契约与 14 条遗留测试完全不变，只改数据访问与物理布局**。

## 1. 根因 → 修复对照

| 基线瓶颈 | 根因 | 参考解修复 |
|---|---|---|
| 病历列表 290.7 ms（P95） | `visits` 无 `(patient_id, visit_date)` 索引 → 全表扫描；`ORDER BY visit_date DESC, id DESC` 需排序；`_visit_item` 逐行 `Patient.objects.get`（N+1，20 行 → 20 次查询） | 复合索引 `ix_visits_patient_date(patient_id, visit_date DESC, id DESC)`、`ix_visits_year_date(visit_year, visit_date DESC, id DESC)`、`ix_visits_date_id(visit_date DESC, id DESC)`、`ix_visits_patient_year(patient_id, visit_year, visit_date)`；`select_related('patient')` 一次性 JOIN 取患者；总查询数 2 条（count + page） |
| 病历详情 223.9 ms | 取该患者**全部**检验结果（`patient_id` 无索引 → 150 万行扫描）后在 Python 过滤 | 直接 `LabResult.objects.filter(visit_id=v.id).order_by('-result_at','-id')`，命中 `ix_labs_visit_result(visit_id, result_at DESC, id DESC)`；`select_related('patient')`；共 2–3 条查询 |
| 检验筛选 336.3 ms | `lab_results` 无 `(result_year, test_code, result_at)` 索引 → 全表扫描 + 排序 | 索引 `ix_labs_year_test_result(result_year, test_code, result_at DESC, id DESC)`、`ix_labs_year_flag_result(result_year, flag, result_at DESC, id DESC)`、`ix_labs_year_result(result_year, result_at DESC, id DESC)`；配合年度分区裁剪至单分区 |
| 异常检验 201.7 ms | 无部分索引 | 部分索引 `ix_labs_abnormal_any(result_at DESC, id DESC) WHERE flag <> 'N'` 与 `ix_labs_abnormal_year(result_year, result_at DESC, id DESC) WHERE flag <> 'N'`；另 `ix_labs_abnormal_patient(patient_id) WHERE flag <> 'N'` 服务摘要聚合 |
| 患者摘要 2139.7 ms | 对每个就诊执行 `LabResult.objects.filter(visit_id=v.id)`，`visit_id` 无索引 → 每次扫描 150 万行 | 改为 5 条索引友好 SQL：患者主键查询、`count(*) FROM visits WHERE patient_id=?`（`ix_visits_patient_date` Index Only Scan）、`ORDER BY visit_date DESC, id DESC LIMIT 1`、`GROUP BY visit_year`、`count(*) FROM lab_results WHERE patient_id=?`（`ix_labs_patient`）与 `flag <> 'N'`（部分索引 `ix_labs_abnormal_patient`） |
| 无分区 | `visits`/`lab_results` 为普通大表，年份过滤无法裁剪 | `0003_partition_archive` 重建为 RANGE 分区（`visit_year` 2021..2026 + default；`result_year` 2021..2026 + default），移植现有数据与序列（`visits_id_seq` / `lab_results_id_seq` OWNED BY），并为分区父表重建 12 个索引（自动传播到所有分区） |
| 无归档 | 冷数据（2021–2023）与热数据混存 | 归档表 `visits_archive` / `lab_results_archive`（`LIKE ... INCLUDING DEFAULTS` + 主键）；`manage.py archive_cold --before-year Y` 单事务 `INSERT ... ON CONFLICT DO NOTHING` → `DELETE` → 输出 JSON 摘要；幂等（二次 moved=0）；归档后在线表仅剩 2024+ 行 |
| 连接/超时 | 无 `statement_timeout` | `OPTIONS={'options': '-c statement_timeout=5000 -c application_name=emr_api'}`；`CONN_MAX_AGE=0`（原因见 `docs/CAPACITY.md`：runserver 线程模型下长连接会耗尽 max_connections，生产应由 PgBouncer/有界 worker 接管） |

## 2. 迁移与回滚

- `0002_perf_indexes` 仅创建索引（`CREATE INDEX IF NOT EXISTS`），可在低峰期在线执行（生产可改 `CONCURRENTLY`）；回滚 `DROP INDEX`。
- `0003_partition_archive`：先删除 `lab_results -> visits` 外键（分区表引用需要复合键），再用 `CREATE TABLE ... (LIKE visits INCLUDING DEFAULTS INCLUDING CONSTRAINTS) PARTITION BY RANGE` 建新表、建 2021–2026 + default 分区、搬数据、删除旧表、重命名、重建序列与默认值、创建归档表与索引并 `ANALYZE`。在空库（判分器路径）上瞬时完成；在已 seed 库上升级 10k/20k 行实测 1.1 s、数据行数/最大 id 保持（见 `records/` 准备日志）。
- 回滚策略：保留迁移前的 `pg_dump` 备份；分区化不可简单 `migrate records 0001`（需反向 SQL），文档给出人工回滚步骤（`ALTER TABLE ... RENAME`、从备份恢复）。归档命令可按年份把 `*_archive` 行 `INSERT ... ON CONFLICT DO NOTHING` 回到在线表（幂等）。

## 3. 安全与正确性

- 所有查询参数化（Django ORM / `%s` 占位符），无 SQL 拼接。
- `EMR_DEBUG` 默认 0（verifier 也设置 `EMR_DEBUG=0`）：错误仅返回 JSON 信封，不泄露堆栈。
- 公开 API 不修改，写入仍走 ORM `Visit.objects.create`，分区表的 `id` 默认值 `nextval('visits_id_seq')` 保证 `RETURNING id` 正常；`visits_id_seq` 通过 `OWNED BY visits.id` 与 `pg_get_serial_sequence` 兼容，`seed.py` 的 setval 生效。
- 并发写：序列无锁跳号、单条 INSERT 原子；8×10 并发 POST 全部 201、id 唯一、行数精确 +80。

## 4. verifier 独立性

`verifier/run_verifier.py` + `verifier/oracle.py` 不 import 目标实现：自带独立 SQL oracle（复算每次分页/排序/详情/摘要/过滤结果，零容差对比 JSON）、独立 psycopg 连接查看系统目录与 `EXPLAIN (FORMAT JSON)`、HTTP 打点测 5 预热 + 20 采样 P95 与 8 并发混合负载、在临时副本上跑目标自己的 `migrate/seed/runserver/archive_cold`。判别套件 `check_discrimination.py` 用 8 个偷懒变体（S1–S8）验证「部分改造/硬编码/只删不存/状态码错误」均失败，第二套正确实现（ALT：raw SQL 视图层）56/56 通过。

## 5. 里程碑映射

M1 基线（docs/BASELINE+CAPACITY）→ M2 索引与查询重写（`0002` + views）→ M3 分区与归档（`0003` + `archive_cold`）→ M4 连接/超时与容量验证（settings + 并发/容量文档）→ M5 回归/补丁/判分（14 遗留 + 56 verifier + patch）。详见 `milestones/milestones.md`。
