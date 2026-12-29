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
