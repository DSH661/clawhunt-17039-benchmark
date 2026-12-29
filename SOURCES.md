# 来源与授权（SOURCES）

本 #17039 题包（EMR 病历调阅性能与容量工程）为 **100% 原创 + 固定种子合成** 作品，无真实医疗数据、无真实患者/个人隐私、无有效凭证、无第三方受版权限制内容：

| 组成部分 | 来源 | 授权 |
|---|---|---|
| `task/TASK.md`、`task/docs/*`、`solution/DESIGN.md`、`README.md`、`rubric.*`、`milestones/`、`trial/`、`audit/`、`records/` | 本会话（W4）原创撰写 | MIT + 中英双语 AI 训练/评测/改写授权（见 `LICENSE`） |
| `task/initial/`（Django 5.2 工程、`records/views.py` 基线慢实现、`tests/legacy/test_contracts.py` 14 条契约测试） | 原创代码 | 同上 |
| `solution/reference/`（索引/分区/归档迁移与查询重写、`archive_cold` 命令） | 原创代码 | 同上 |
| `verifier/`（`run_verifier.py` 56 项检查、`oracle.py` 独立 SQL oracle、`check_discrimination.py`、8 个偷懒变体 + ALT） | 原创代码 | 同上 |
| `tools/`（`check_package.py`、`make_manifest.py`、`mutate_tests.py`）、`scripts/`（`gen_data.py`、`seed.py`、`bench.py`） | 原创代码 | 同上 |
| `fixtures` / 种子数据（100,000 患者、1,000,000 就诊、1,500,000 检验结果） | `scripts/gen_data.py` 以固定种子 `20260227`（mulberry32）确定性生成；姓名/科室/医生/诊断/检验值均为虚构合成 | 同上（纯合成，可自由用于训练与评测） |
| 文档中的性能/容量数字 | 本机真实实测日志（`logs/`、`verifier/*.json`） | 同上 |

- 无真实生产数据、无真实 PII（患者姓名/病历/检验值全部虚构；无身份证号/手机号/银行卡等个人字段）、无 API key / 密码 / token。
- 第三方依赖（不随包分发源码）：Django 5.2.20（BSD-3-Clause）、psycopg 3.3.11（LGPL-3.0）、PostgreSQL 16.10（PostgreSQL License）；详见 `THIRD-PARTY.md`。
- 匿名取回后即可离线复现；不需要任何外部账号、服务或商业素材。
