# TRIAL — 三档试做记录（#17039 EMR 性能与容量工程）

试做方式：本机无外部 LLM API，采用**脚本化三档 solve 尝试**（empty = 原始 initial；partial = 仅加索引的 S1；full = 参考解），每档均由独立 verifier 在真实 PostgreSQL 16.10 全量数据上判分。

| 档位 | 说明 | 结果 | 通过/总数 | 失败 ID | 耗时 |
|---|---|---|---:|---|---:|
| empty | empty submission = untouched task/initial baseline (naive OR | FAIL | 33/56 | C03, C04, C05, C06, E01, E02, E03, E04, E05, E06, E07, E08, E09, E10, E11, E12, P02, P03, P04, P05, P06, P09, P11 | 300.5 s |
| partial | partial solution = reference with only indexes added (S1-ind | FAIL | 47/56 | C03, C04, C05, C06, E03, E04, E08, E09, E10 | 154.7 s |
| full | reference solution (indexes + query rewrite + yearly partiti | PASS | 56/56 |  | 146.4 s |

- 失败点：empty 失败在性能/计划/分区/归档（P02–P06,P09,P11,E01–E12,C03–C06）；partial（只加索引 S1，仍用基线式查询/无分区/无归档）仍失败在分区/归档/执行计划（C03,C04,C05,C06,E03,E04,E08,E09,E10），证明「只加索引不分区/不归档」不可通过；full 全过。
- 时间戳/等待/token：见 `records/timeline.json`、`records/tokens.json`；试做耗时即 verifier 实测耗时（empty 300.5 s / partial 154.7 s / full 146.4 s）。
