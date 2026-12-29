# 复现步骤（#17039 EMR 性能与容量工程）

## 1. 环境
- 实测环境：Windows 11 x64（无 Docker/make/Harbor 运行器）、Python 3.12.10、Django 5.2.20、psycopg 3.3.11、PostgreSQL 16.10（原生实例，trust 认证，`log_statement=all`）。
- 判分器仅依赖 Python 标准库 + psycopg（已随环境安装）；不需要联网、账号或外部服务。
- 数据库连接通过环境变量：`EMR_DB_HOST`(127.0.0.1)、`EMR_DB_PORT`(54329)、`EMR_DB_USER`(postgres)、`EMR_DB_PASSWORD`('')、`EMR_DB_NAME`。本机验证时使用端口 54330 的本地 PostgreSQL 16.10 实例（可用任意端口，只需设置同一组环境变量）。

## 2. 初始 workspace（initial）
```powershell
$env:PYTHONUTF8 = "1"; $env:EMR_DB_HOST="127.0.0.1"; $env:EMR_DB_PORT="54329"; $env:EMR_DB_USER="postgres"
cd task\initial
python -X utf8 manage.py migrate --noinput
python -X utf8 scripts/seed.py            # 全量：100000 患者 / 1000000 就诊 / 1500000 检验（约 37 s）
python -X utf8 manage.py test tests.legacy -v 1   # 14 tests OK
python -X utf8 manage.py runserver 127.0.0.1:8000 --noreload
# 另开终端：
python -X utf8 scripts/bench.py --base http://127.0.0.1:8000 --threads 1 --samples 20
```

## 3. 参考解（reference）与补丁
```powershell
cd solution\reference
python -X utf8 manage.py migrate --noinput     # 0001 → 0002(索引) → 0003(分区/归档表)
python -X utf8 scripts/seed.py                 # 约 90 s（分区 + 12 索引）
python -X utf8 manage.py test tests.legacy -v 1
python -X utf8 scripts/bench.py --base http://127.0.0.1:8000 --threads 1 --samples 20
python -X utf8 manage.py archive_cold --before-year 2024   # 归档 2021–2023 冷数据（幂等）
# 补丁（initial → reference，7 文件）：
cd task\initial_copy && git apply ..\..\solution\reference-solution.patch
```

## 4. 独立判分器（verifier，56 项）
```powershell
cd <package root>
python -X utf8 verifier\run_verifier.py --target solution\reference --out verifier\report.json   # 56/56 PASS（~146 s）
python -X utf8 verifier\run_verifier.py --target task\initial --out verifier\starter-report.json # 33/56 FAIL（预期）
python -X utf8 verifier\check_discrimination.py          # ALT 56/56 PASS；S1–S8 FAIL 命中 must_fail
python -X utf8 tools\mutate_tests.py                     # 12 个逻辑变异体全部 killed
```
- 判分器黑盒：把 target 拷到临时目录、建一次性数据库 `emr_v_*`、跑 `manage.py migrate` + `scripts/seed.py`、启动目标自带 `runserver`，仅通过 HTTP、独立 psycopg 连接、PostgreSQL 系统目录与 `EXPLAIN (FORMAT JSON)` 判定；结束后停进程、删库、清临时目录。不 import 被测代码。
- 环境变量：`EMR_DB_HOST/PORT/USER/PASSWORD`（与上文一致）；`EMR_VERIFY_SCALE=small` 仅用于快速调试（性能/EXPLAIN 预算以 full 为准）；`EMR_VERIFY_KEEP=1` 保留临时目录排查。
- 判分耗时：full 规模单次约 2 分钟（seed 70–90 s、检查 40–50 s）。

## 5. 题包自检与清单
```powershell
python -X utf8 tools\check_package.py --no-write   # 4/4 parts present + manifest ok
python -X utf8 tools\gen_data.py --check 2>$null; python -X utf8 task\scripts\...  # 实际命令：python -X utf8 scripts\gen_data.py --check（在 workspace 内）
```

## 6. 边界说明
- 造题机无 Docker/make/Harbor 运行器：`environment/Dockerfile`、`solution/solve.sh`、`tests/test.sh` 仅做静态检查（`bash -n` 类语法校验未执行），全部实测数据来自原生 PostgreSQL 16.10 + Django runserver。
- 合成数据：全部为虚构患者/就诊/检验数值（seed=20260227），无真实医疗数据、无真实 PII、无凭证。
