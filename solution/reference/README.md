# EMR 病历调阅平台 — initial workspace（基线，带性能与容量瓶颈）

Django 5.2 + psycopg 3 + PostgreSQL 16.10 的合成 EMR（电子病历）子系统：患者 / 就诊 / 检验结果 / 审计日志，
提供病历列表、病历详情、检验查询、异常检验、患者摘要与新建就诊等 JSON API。全部数据为脚本生成的合成数据
（无真实患者、无真实 PII）。

## 快速开始（原生 PostgreSQL 16，本机实测路径）

```powershell
$env:PYTHONUTF8 = "1"
$env:EMR_DB_HOST = "127.0.0.1"; $env:EMR_DB_PORT = "54329"; $env:EMR_DB_USER = "postgres"
$env:EMR_DB_NAME = "emr_dev"
python -X utf8 manage.py migrate --noinput
python -X utf8 scripts/seed.py --scale small     # 开发用 2,000 / 10,000 / 20,000；全量见 docs/repro.md
python -X utf8 manage.py test tests.legacy -v 1  # 14 条既有契约测试
python -X utf8 manage.py runserver 127.0.0.1:8000 --noreload
```

- 环境变量：`EMR_DB_NAME/EMR_DB_HOST/EMR_DB_PORT/EMR_DB_USER/EMR_DB_PASSWORD`、`EMR_DEBUG`、`EMR_SECRET_KEY`。
- `Dockerfile` / `docker-compose.yml` / `Makefile` 仅作参考（造题机无 Docker/make，未在本机执行）。
- 任务与目标 SLO 见题包 `task/TASK.md`，基线数据与复现见 `task/docs/baseline.md`、`task/docs/repro.md`。
