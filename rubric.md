# 验收 rubric（#17039 EMR 病历调阅性能与容量工程）

共 32 条，全部为**是/否**判定；全部为「是」方可通过验收（V2 增加真实独立模型试做与反作弊审计两条）。

| ID | 类别 | 达标条件（是/否） | 判定方法 | 证据 |
|---|---|---|---|---|
| R01 | 视觉 | 题包目录结构清晰，README 一页可读懂四件套与验证命令，无缺失目录 | 目录扫描 + check_package | README.md / check_package 4/4 |
| R02 | 视觉 | 日志/报告均为可读 UTF-8 JSON 或表格，含分组通过数与失败 ID 清单 | 读取 verifier/*.json 与 logs/* | verifier/report.json、starter-report.json |
| R03 | 视觉 | EXPLAIN 证据以文本/JSON 保存，可直观看懂计划节点（Index/Seq Scan/分区） | 检查 verifier/evidence 与报告 E 组证据 | verifier/evidence/explain-*.txt |
| R04 | 视觉 | 基线 vs 参考解性能对比表含真实数字与预算列，无占位符 | 读取 docs/BASELINE.md、solution/BENCHMARKS.md | BENCHMARKS.md §2 |
| R05 | 功能 | task/initial 可在新库 migrate + seed（full/small）+ 14 条遗留测试通过 | 复跑命令 | logs/legacy-tests.log、clean-repro |
| R06 | 功能 | 8 个 HTTP API 契约与 14 条遗留测试在 initial 与 reference 均通过 | verifier G/R 组 + legacy tests | report.json G/R 全过 |
| R07 | 功能 | 参考解索引、分区（2021–2026+default）与归档表真实存在于 PG 目录 | E01/E08/E09/E10 检查 | report.json E 组 |
| R08 | 功能 | visits/lab_results 按年份声明式 RANGE 分区，按年查询计划裁剪到单分区 | E03/E04 检查（pg_get_partkeydef + EXPLAIN） | report.json E03/E04 |
| R09 | 功能 | archive_cold --before-year 2024 原子搬迁 <2024 数据并幂等（二次 moved=0） | C04/C05 检查 | report.json C04/C05 |
| R10 | 功能 | 归档后 API 只暴露在线数据（2021 为空、归档就诊 404、摘要按在线表） | C06 检查 | report.json C06 |
| R11 | 功能 | POST /api/visits 201 持久化、visit_year 由日期推导、detail/summary 即时反映（无陈旧缓存） | G12 检查 | report.json G12 |
| R12 | 功能 | 错误参数/缺失资源/方法不允许返回 400/404/405 JSON 信封 | R01–R04、S05 检查 | report.json R/S 组 |
| R13 | 功能 | 分区路由：新写入按 visit_year 进入对应年度分区 | C03 检查（ONLY visits_2026） | report.json C03 |
| R14 | 功能 | 并发写 8×10 POST 全部 201、id 唯一、行数 +80 | C01 检查 | report.json C01 |
| R15 | 定量 | reference verifier 56/56 PASS（G12/P12/E12/C6/R8/S6） | run_verifier --target solution/reference | verifier/report.json |
| R16 | 定量 | starter（空提交）FAIL：33/56，失败 23 项为性能/索引/分区/归档 | run_verifier --target task/initial | verifier/starter-report.json |
| R17 | 定量 | 6 个读接口 P95 全部 ≤ 预算（visits 180/detail 150/labs 180/abnormal 150/summary 150/healthz 50 ms） | P01–P06（5 预热+20 采样） | report.json P 组 evidence |
| R18 | 定量 | 并发混合负载 8×30=240 请求：错误率 0，P95 ≤ 400 ms | P08/P09 检查 | report.json P08/P09 |
| R19 | 定量 | POST /api/visits P95 ≤ 150 ms；冷启动首请求 ≤ 600 ms；page_size=100 ≤ 260 ms；abnormal limit=200 ≤ 220 ms | P07/P10/P11/P12 | report.json P07/P10/P11/P12 |
| R20 | 定量 | 12 条典型查询计划零 Seq Scan，全部走索引/Index Only/Bitmap | E02/E05/E06/E07/E11/E12 | report.json E 组 |
| R21 | 定量 | 索引目录 9/10 模式（复合/部分/覆盖）匹配（阈值 ≥8） | E01 检查 | report.json E01 |
| R22 | 定量 | 判别：ALT 56/56 PASS；S1–S8 全部 FAIL 且命中 must_fail | check_discrimination.py | verifier/discrimination-report.json |
| R23 | 定量 | 变异测试：12 个逻辑变异体 12/12 killed | tools/mutate_tests.py | verifier/mutation-report.json |
| R24 | 定量 | 证词一致性：G01 计数 100000/1000000/1500000、DB 大小 289→849 MB、seed 39.0→97.4 s | verifier G01 与 docs/BASELINE、BENCHMARKS | logs/verifier-*.log |
| R25 | 交付 | Harbor 布局齐全：task.toml/instruction.md/environment/solution/tests + 标准题包 | check_package 4/4 parts | package-report.json |
| R26 | 交付 | 里程碑拆解 M1–M5 + DAG + 5 个可执行检查点全部 OK | logs/milestones.log | milestones/ |
| R27 | 交付 | 试做记录完整：V2 真实独立模型试做 run2（新会话沙箱，opencode-go/deepseek-v4.1-flash#max，判分 56/56 PASS）+ run1 失败记录（免费模型 429 中转保留）+ 原三档脚本化补充基线 + 时间戳/等待/token 实测记录 | trial/trial.json、trial/model-trial/、records/timeline.json、tokens.json | trial/model-trial/verifier-report.json、safety-scan.json、run1_failed/ |
| R28 | 交付 | 反作弊审计 14 项全 pass（判分器不 import 目标、临时库、oracle 独立等） | audit/anti_cheat_checks.json | audit/ |
| R29 | 来源 | LICENSE 为 MIT 并含中英文 AI 训练/评测/改写授权；SOURCES 声明原创与 100% 合成数据、无真实数据/凭证/PII | check_package provenance + 人工抽检 | LICENSE、SOURCES.md |
| R30 | 来源 | 不重复性声明与第三方清单齐全；不随包分发第三方代码/素材 | check_package + UNIQUENESS/THIRD-PARTY | UNIQUENESS.md、THIRD-PARTY.md |
| R31 | 定量 | 真实独立模型试做可核验：新会话沙箱（无参考解/判分器）由独立模型自主完成改造，官方 verifier 事后判分 56/56 PASS（102.6 s），transcript sha256 与 manifest 一致、diff.patch 可逐字节重建 workspace-final | trial/model-trial/{session-meta,transcript,transcript-manifest,changed-files,diff.patch,workspace-final.sha256,verifier-report}.json | trial/model-trial/README.md §3–§4 |
| R32 | 定量 | 模型试做反作弊审计与失败记录：safety-scan 显示沙箱外路径 0 / 禁用路径 0 / 联网 0 / 非允许依赖 0，遗留契约与 gen_data.py 逐字节未改；run1 免费模型 429 失败记录完整保留 | trial/model-trial/safety-scan.json、run1_failed/；tools/run_anti_cheat.py A15/A16 | audit/anti_cheat_checks.json 16/16 pass |
