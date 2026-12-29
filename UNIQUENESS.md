# 不重复性声明（UNIQUENESS）

- 本题为 ClawHunt **#17039**（`[客户代发] B4 性能与容量工程·医疗 EMR·困难·#08026`）专属题包，与队列内其他 EMR/性能题在业务域模型、数值表、schema、数据分布、检查项与变体上均不同。
- 专属要素：
  - 表 `patients/visits/lab_results/audit_logs`、100k/1M/1.5M 固定种子 20260227 数据与年份分布 8/14/18/20/20/20%；
  - 8 个 HTTP 接口与精确 JSON 契约（`VisitItem`/`LabItem`/摘要字段）；
  - 12 条索引模式（`ix_visits_patient_date` 等）、RANGE 年度分区 2021–2026 + default、`visits_archive`/`lab_results_archive` 与 `archive_cold` 语义；
  - 56 项检查（G/P/E/C/R/S 六组）与阈值（P95 180/150/180/150/150 ms、并发 8×30 ≤ 400 ms、并发写 8×10）；
  - 8 个偷懒变体（S1 只加索引、S2 只分区 visits、S3 缺检验复合索引、S4 忽略患者过滤、S5 无异常部分索引、S6 归档只删不存、S7 POST 状态码错误、S8 摘要漏 L）与 ALT（raw SQL 视图层）。
- 参考解结构（Django ORM + 迁移 0002/0003 + `archive_cold`）与 ALT（psycopg 原生 SQL 视图层）均独立于队列内其他订单的实现。
- 无真实患者数据；无外部素材；不复制任何其他题包的代码或数据。
