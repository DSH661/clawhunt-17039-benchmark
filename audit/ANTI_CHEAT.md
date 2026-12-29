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
