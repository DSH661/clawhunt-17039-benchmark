# 里程碑拆解与依赖图（#17039 EMR 性能与容量工程）

## 阶段表（M1–M5）

| 里程碑 | 目标 | 输入 | 产物 | 验收命令 | 预计耗时 | 依赖 |
|---|---|---|---|---|---|---:|---|
| **M1 基线复现** | 跑通 initial 并量化瓶颈 | `task/initial/`、`scripts/gen_data.py`、`seed.py` | `docs/BASELINE.md`、`docs/CAPACITY.md`、基线 P95/计划数据 | `python verifier/run_verifier.py --target task/initial --out verifier/starter-report.json`（33/56 FAIL）；`manage.py test tests.legacy`（14 OK） | 20–30 min | — |
| **M2 索引与查询重写** | 复合/部分索引 + 消除 N+1 + 摘要聚合 | M1 基线数据 | `0002_perf_indexes.py`、`records/views.py`（select_related / visit_id / 聚合 SQL） | `EXPLAIN` 检查（E01/E02/E05–E07/E11/E12）通过；P02–P06 达标 | 60–90 min | M1 |
| **M3 分区与归档** | 年度 RANGE 分区 + 归档表 + `archive_cold` 幂等 | M2 索引 | `0003_partition_archive.py`、`archive_cold.py` | E03/E04/E08/E09/E10、C03–C06 通过 | 60–90 min | M2 |
| **M4 连接/超时与容量** | 连接边界、statement_timeout、容量文档与并发验证 | M3 | `settings.py`（OPTIONS/CONN_MAX_AGE）、`docs/CAPACITY.md` 扩展 | P07–P12、C01/C02 通过；8×30 并发混合 P95 ≤ 400ms | 30–45 min | M3 |
| **M5 回归与交付** | 14 遗留 + 56 verifier + 判别/变异 + patch + 打包 | M2–M4 | `reference-solution.patch`、`verifier/*.json`、`logs/`、`MANIFEST.sha256` | `run_verifier --target solution/reference` 56/56；`check_discrimination.py` ALL OK；`mutate_tests.py` 12/12；`check_package.py --no-write` 4/4 + manifest ok | 45–60 min | M1–M4 |

## 依赖图（DAG）

```mermaid
graph LR
  M1[M1 基线复现] --> M2[M2 索引与查询重写]
  M2 --> M3[M3 分区与归档]
  M3 --> M4[M4 连接/超时与容量]
  M2 --> M5[M5 回归与交付]
  M3 --> M5
  M4 --> M5
```

文本 DAG：`M1 -> M2 -> M3 -> M4 -> M5`，另有 `M2 -> M5`、`M3 -> M5` 两条汇合边（M5 需要 M2–M4 的全部产物）。

## 检查点（可执行）

`milestones/checkpoints/checkpoint_m1.py` … `checkpoint_m5.py`，每个打印一行 JSON `{id, name, ok, details}` 并在通过时输出 `[Mk] PASS`；`python milestones/run_all.py` 顺序执行 5 个检查点，末行 `MILESTONES 5/5 OK`（原始输出见 `logs/milestones.log`）。
检查点实际执行：M1 在 initial 上跑 `manage.py check` + `manage.py test tests.legacy`；M2/M3/M4 对参考解的迁移 SQL/视图/settings/容量文档做结构与模式断言；M5 在 `EMR_VERIFY_SCALE=small` 下真实运行 `verifier/run_verifier.py --target solution/reference` 并断言 56/56。
