# 容量规划（CAPACITY）

## 1. 数据规模与增长假设

| 表 | 基线行数 | 单行估计 | 基线大小（含索引） | 年增长假设 |
|---|---:|---:|---:|---:|
| patients | 100,000 | ~80 B | ~15 MB | +15,000 / 年 |
| visits | 1,000,000 | ~110 B | ~120 MB | +250,000 / 年（+25%） |
| lab_results | 1,500,000 | ~90 B | ~150 MB | +375,000 / 年（+25%） |
| 合计（initial，实测 `pg_database_size`） | — | — | **289 MB** | 约 +90–110 MB / 年 |

参考解（分区 + 12 个复合/部分索引 + 归档表）实测数据库大小 **849 MB**（索引约占 500+ MB，见 `solution/BENCHMARKS.md`）。索引带来的存储开销约为原表的 2.5–3 倍，属于以空间换 P95 的合理代价；归档表在迁移后与在线表分离，可按年 detach/dump 到冷存储。

## 2. 分区与归档策略

- `visits` 按 `RANGE(visit_year)` 年度分区（2021..2026 + `visits_default`）；`lab_results` 按 `RANGE(result_year)` 年度分区（2021..2026 + `lab_results_default`）。分区键均为整数年份，写入自动路由；按年份过滤的查询 EE 计划裁剪到单分区（`E03`/`E04`）。
- 保留窗口：在线数据默认保留最近 3 年（2024+）。`python manage.py archive_cold --before-year 2024` 在单个事务中把 `visit_year < 2024` 的就诊与 `result_year < 2024` 的检验复制到 `visits_archive` / `lab_results_archive` 后从在线分区删除；重复执行 moved=0（幂等）。归档后在线 API 只暴露 2024+ 数据（约 -40% 行数），2021–2023 分区可进一步 `DETACH PARTITION` 后离线。
- 实测（全量数据）：`archive_cold --before-year 2024` 搬迁 2021–2023 年 399,807 就诊 + 598,565 检验到 `visits_archive` / `lab_results_archive`（见 `logs/verifier-reference.log` 的 C04 摘要），在 verifier 的 C 组（C01–C06：80 并发写 + 两次归档）总耗时 15.2 s 内完成，在线表行数精确减少。
- 未来扩展：每年新增一个 `visits_YYYY` / `lab_results_YYYY` 分区（DDL 可脚本化，`milestones` 中给出模板）；超过 5,000 万行时可考虑按季度分区或按年份把归档分区 `DETACH` 到独立表空间。

## 3. 索引与查询策略

- 访问路径（B-Tree，除特别说明）：
  - `visits(patient_id, visit_date DESC, id DESC)` — 患者病历列表/分页/排序；`visits(patient_id, visit_year, visit_date)` — 患者+年份；`visits(visit_year, visit_date DESC, id DESC)` — 年份筛选；`visits(visit_date DESC, id DESC)` — 无筛选首页。
  - `lab_results(visit_id, result_at DESC, id DESC)` — 就诊详情检验列表。
  - `lab_results(result_year, test_code, result_at DESC, id DESC)`、`(result_year, flag, result_at DESC, id DESC)`、`(result_year, result_at DESC, id DESC)` — 检验筛选与排序。
  - `lab_results(patient_id)` 与部分索引 `(patient_id) WHERE flag <> 'N'` — 患者摘要聚合（`count(*)` 走 Index Only Scan）。
  - 部分索引 `(result_at DESC, id DESC) WHERE flag <> 'N'` 与 `(result_year, result_at DESC, id DESC) WHERE flag <> 'N'` — 异常检验列表（含/不含年份）。
  - 分区父表上的索引会自动传播到每个年度分区与 default 分区（`CREATE INDEX ... ON visits`）。
- 查询重写：`visits` 列表用 `select_related('patient')`（或手写 JOIN）消除 N+1；详情只按 `visit_id` 取检验（不再加载整患者检验）；摘要改为 5 条索引友好 SQL（见 `solution/DESIGN.md`）。

## 4. 连接、事务与运行时建议

- **runserver 线程模型**：Django `runserver --noreload` 为每个请求起线程；若设置 `CONN_MAX_AGE>0`，每个线程的连接会滞留，实测 300+ 请求会撞 `max_connections=100` 产生 `FATAL: sorry, too many clients already`（500）。因此参考解保持 `CONN_MAX_AGE=0`（每请求短连接），并设置 `OPTIONS={'options': '-c statement_timeout=5000 -c application_name=emr_api'}` 防止慢查询拖垮连接。
- 生产部署建议：使用有界 worker 的 WSGI 服务器（gunicorn `--workers 4 --threads 4` 或 uWSGI）+ PgBouncer（transaction pooling）后再开启 `CONN_MAX_AGE`；数据库 `max_connections=200`、`shared_buffers=25% RAM`、`effective_cache_size=60% RAM`、`work_mem=16MB`。
- Autovacuum：`visits`/`lab_results` 写入密集，建议 `autovacuum_vacuum_scale_factor=0.02`、`autovacuum_analyze_scale_factor=0.01`；归档批量删除后手动 `VACUUM (ANALYZE)` 或等待 autovacuum。
- 缓存与只读副本：短期可在应用层缓存医院字典与热门患者摘要（注意写后失效，verifier 的 G12/C06 验证无陈旧缓存）；长期把报表/归档查询路由到只读副本。

## 5. 容量验证结论

- 全量数据 P95 全部达标（见 `solution/BENCHMARKS.md`），8 并发混合负载错误率 0、P95 ≈ 223 ms（预算 400 ms）；
- 归档后在线行数减少 ~40%，`visits` 2021 年查询返回 0 条（已归档），2024+ 查询结果与独立 oracle 完全一致；
- 存储余量：数据库 849 MB，单机 13 GB 剩余磁盘可容纳 >10 年在线数据（归档后在线仅保留近 3 年，增长压力更小）。
