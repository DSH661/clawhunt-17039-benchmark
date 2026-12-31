# Token 估算（tokens）

方法：**char/4 粗估**（已明确标注为估算，未使用外部 tokenizer）。

| 范围 | 字符数 | 估算 token |
|---|---:|---:|
| task docs (TASK/BASELINE/CAPACITY/repro) | 16318 | 4080 |
| initial workspace (code + tests + scripts) | 39979 | 9995 |
| reference solution (code + migrations + docs) | 58501 | 14625 |
| verifier (run_verifier + oracle + variants + reports) | 131089 | 32772 |
| docs/rubric/milestones/trial/audit/records | 40856 | 10214 |
| logs raw outputs | 0 | 0 |
| **合计** | **286743** | **71686** |

## V2 真实模型试做 token（实测，非估算；`trial/trial.json::model_trial`）

来源：OpenCode 会话 SQLite 数据库 `~/.local/share/opencode/opencode.db` 的 `session_v2` / `session_message`（只读导出，原始字段，未做字符换算）。

| 运行 | 会话 | 模型 | input | output | reasoning | cache_read | cache_write | cost | 耗时 |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| run2（成功，判分 56/56 PASS） | `ses_d338648f5ffe5h703FGl6gghdk` | `opencode-go/deepseek-v4.1-flash#max` | 257,840 | 22,816 | 39,946 | 1,777,408 | 0 | 0.0 | 606.73 s |
| run1（失败记录：免费模型 429） | `ses_d338a9bbdffes9h09h4aV129bR` | `opencode/deepseek-v4.1-flash-free#max` | 65,576 | 13,922 | 17,351 | 513,536 | 0 | 0.0 | 194.33 s |

- run2 过程规模：38 消息 / 95 parts / 58 次工具调用（{"read": 2, "shell": 26, "ctx_search": 3, "ctx_execute": 8, "write": 14, "edit": 5}）；run1：19 消息 / 89 parts / 75 次工具调用。
- 明细：`trial/model-trial/session-meta.json`、`trial/model-trial/transcript.json`（逐轮 tokens）、`trial/model-trial/run1_failed/`。
- 说明：上方 char/4 表为**包体积估算**，仅作补充；V2 真实模型试做 token 为 OpenCode 会话库实测原始值。
