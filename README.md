# #17039 — EMR 病历调阅性能与容量工程（Harbor 超长程基准题包）

一个完整、自包含的 **Harbor** 基准任务包：**医疗 EMR · 性能与容量工程 · 困难**（来源订单 ClawHunt #17039 / `#08026`）。
把一个故意慢的 Django 5.2 + PostgreSQL 16 EMR 子系统（10 万患者 / 100 万就诊 / 150 万检验）改造为满足 P95 SLO 与容量目标的系统：
复合/部分索引、消除 N+1、声明式年度分区、冷数据归档、执行计划裁剪、零 Seq Scan、并发与容量验证——同时保持 8 个 HTTP 接口契约与 14 条遗留契约测试不变，直到独立判分器 **56/56** 通过。

> **V2 修订（rework）**：在授权隔离沙箱中完成一次**真实独立模型试做**（新会话 `ses_d338648f5ffe5h703FGl6gghdk`，`opencode-go/deepseek-v4.1-flash#max`），模型离场后官方判分器 **56/56 PASS**（102.6 s）；run1（免费模型 429 配额中断）作为失败记录保留；完整证据见 `trial/model-trial/`（含 `run1_failed/`）。原三档脚本化试做降级为补充基线。

## 包结构与四件套

| 部分 | 路径 | 内容 |
|---|---|---|
| **Harbor 入口** | `task.toml`、`instruction.md`、`environment/Dockerfile`、`solution/solve.sh`、`tests/test.sh` | 题元数据、任务指令、环境镜像（参考，未在本机执行）、参考解/判分入口 |
| **task 题** | `task/TASK.md`、`task/docs/{BASELINE,CAPACITY,repro}.md`、`task/initial/` | 完整规格与 SLO；基线实测与容量规划；可运行 initial（Django 工程、基线慢实现、14 条遗留契约测试、确定性数据生成/导入/bench） |
| **solution 参考解** | `solution/DESIGN.md`、`solution/BENCHMARKS.md`、`solution/reference/`、`solution/reference-solution.patch` | 迁移 0002（索引）+ 0003（分区/归档表/索引重建）、`archive_cold` 管理命令、查询重写、settings 超时边界；patch 可 `git apply` 到 initial |
| **verifier 判分** | `verifier/run_verifier.py`、`verifier/oracle.py`、`verifier/check_discrimination.py`、`verifier/variants/`、`verifier/{report,starter-report,discrimination-report,mutation-report}.json`、`verifier/evidence/` | 独立黑盒判分 56 项（G 金标准 12、P 性能 12、E 计划/索引/分区 12、C 并发/归档 6、R 契约 8、S 冒烟 6）；9 个判别变体（ALT + S1–S8）；12 个逻辑变异体 |
| **Harbor 附加件** | `milestones/`（M1–M5 + DAG + 5 检查点）、`records/`（时间戳/等待/token）、`trial/`（V2 真实独立模型试做 `model-trial/` + run1 失败记录 + 三档脚本化基线）、`audit/`（16 项反作弊） | 满足「里程碑拆解+依赖图+检查点、时间戳/等待时长/token 记录、模型试做、反作弊审计」 |
| **溯源** | `LICENSE`（MIT + 中英文 AI 训练/评测/改写授权）、`SOURCES.md`、`THIRD-PARTY.md`、`UNIQUENESS.md`、`rubric.md/json`、`tools/`、`logs/`、`MANIFEST.sha256`、`package-report.json` | 原创 + 合成数据声明、100 分 rubric（是/否）、原始日志、SHA-256 清单 |

## 结果速查（全部真实实测）

| 目标 | 结果 | 分组 G/P/E/C/R/S | 耗时 |
|---|---|---|---:|
| `solution/reference` | **56/56 PASS** | 12/12 · 12/12 · 12/12 · 6/6 · 8/8 · 6/6 | 146.4 s（seed 97.4 s） |
| `task/initial`（空提交） | **33/56 FAIL**（23 项设计内失败） | 12/12 · 5/12 · 0/12 · 2/6 · 8/8 · 6/6 | 300.5 s |
| ALT（第二套正确实现） | **56/56 PASS** | 全组 | 145.5 s |
| S1–S8（偷懒变体） | **全部 FAIL 且命中 must_fail** | 见 `verifier/discrimination-report.json` | — |
| M01–M12（变异体） | **12/12 killed** | 见 `verifier/mutation-report.json` | — |
| 独立模型试做 run2（新会话沙箱，`opencode-go/deepseek-v4.1-flash#max`） | **56/56 PASS** | 12/12 · 12/12 · 12/12 · 6/6 · 8/8 · 6/6 | 判分 102.6 s（试做 606.7 s，58 次工具调用） |
| 独立模型试做 run1（免费模型 429 配额中断，失败记录保留） | 中断（未判分） | 见 `trial/model-trial/run1_failed/` | 194.3 s |

## 一分钟验证

```powershell
$env:PYTHONUTF8="1"; $env:EMR_DB_HOST="127.0.0.1"; $env:EMR_DB_PORT="54329"; $env:EMR_DB_USER="postgres"
python tools\check_package.py --no-write                # 4/4 parts present + manifest ok
python verifier
un_verifier.py --target solution
eference --out verifier
eport.json   # 56/56
python verifier
un_verifier.py --target task\initial --out verifier\starter-report.json # 33/56 FAIL
python verifier\check_discrimination.py                 # ALT PASS; S1-S8 FAIL
python tools\mutate_tests.py                            # 12/12 killed
```

## 边界说明
- 造题机无 Docker/make/Harbor 运行器：相关脚本仅静态提供，未在本机执行；全部实测来自原生 PostgreSQL 16.10 + Django 5.2.20 + psycopg 3.3.11。
- 数据 100% 固定种子合成（seed=20260227），无真实患者/隐私/凭证。
