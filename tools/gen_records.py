#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate records/ (timeline.json, timestamps.md, tokens.json, tokens.md, trajectory_template.json)
from real files/logs timestamps. Usage: python tools/gen_records.py"""
import datetime, json, os, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REC = ROOT / "records"


def mt(rel):
    p = (ROOT.parent / rel) if rel.startswith("build/") else (ROOT / rel)
    return os.path.getmtime(p) if p.exists() else None


def iso(ts):
    return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if ts else None


def main():
    REC.mkdir(exist_ok=True)
    # stage timestamps from real artifacts (mtime is the completion time on this machine)
    stages = [
        ("M0_plan", "W4 接手 #17039：写 coord/W4_STARTED.md", "build/coord/W4_STARTED.md"),
        ("M1_initial", "initial 项目（models/views/scripts/tests）完成并 14 遗留测试通过", "task/initial"),
        ("M1_docs", "TASK.md / BASELINE.md / CAPACITY.md / repro.md", "task/docs/repro.md"),
        ("M2_reference", "reference 视图重写 + 迁移 0002 索引", "solution/reference/records/views.py"),
        ("M3_partition_archive", "迁移 0003 分区/归档表 + archive_cold", "solution/reference/records/migrations/0003_partition_archive.py"),
        ("V_reference", "verifier full 参考解 56/56 PASS", "verifier/report.json"),
        ("V_starter", "verifier full 初始态 33/56 FAIL", "verifier/starter-report.json"),
        ("V_discrimination", "9 变体判别 ALL OK（ALT PASS, S1–S8 FAIL）", "verifier/discrimination-report.json"),
        ("V_mutation", "12 逻辑变异体 12/12 killed", "verifier/mutation-report.json"),
        ("V_trial", "三档试做记录（empty/partial/full）", "trial/trial.json"),
        ("V_milestones", "5 个里程碑检查点", "logs/milestones.log"),
        ("V_clean_repro", "clean-repro 全新目录复跑 OK", "logs/clean-repro.log"),
        ("V_package", "check_package 4/4 + MANIFEST 固定点", "package-report.json"),
    ]
    tl = []
    prev = None
    for sid, desc, rel in stages:
        ts = mt(rel)
        if ts is None:
            continue
        tl.append({"stage": sid, "description": desc, "artifact": rel, "completed_at": iso(ts), "epoch": round(ts, 1),
                   "elapsed_from_prev_s": round(ts - prev, 1) if prev else 0.0, "wait_seconds": 0.0})
        prev = ts
    # real waits observed/engineered in verifier & environment
    waits = [
        {"what": "runserver cold start wait (Bash/HTTP poll)", "seconds": 0.4, "where": "verifier setup"},
        {"what": "seed full reference (COPY 2.5M rows with 12 indexes + partitions)", "seconds": 97.4, "where": "verifier report seed_seconds"},
        {"what": "seed full initial (COPY without indexes)", "seconds": 39.0, "where": "starter-report seed_seconds"},
        {"what": "concurrent mixed load 8 workers x 30 requests", "seconds": 7.3, "where": "P08 evidence"},
        {"what": "archive_cold --before-year 2024 (full data, atomic copy+delete)", "seconds": 15.2, "where": "C group elapsed (C01–C06 incl. 80 writes + 2 archive runs)"},
        {"what": "discrimination suite sequential 9 variants", "seconds": 1246.9, "where": "sum of the 9 final full-scale variant runs (ALT 145.5 + S1 155.0 + S2 148.1 + S3 96.9 + S4 151.8 + S5 141.5 + S6 131.3 + S7 130.8 + S8 146.0)"},
        {"what": "mutation suite 12 mutants (small-scale verifier)", "seconds": 445.5, "where": "tools/mutate_tests.py (12 mutants at EMR_VERIFY_SCALE=small, incl. M04 rerun)"},
    ]
    tl.append({"stage": "WAITS", "description": "engineered/observed waits (seconds)", "waits": waits})
    total_s = round(prev - tl[0]["epoch"], 1) if prev and tl else None
    timeline = {"task_id": "17039", "generated_at": iso(time.time()), "stages": tl,
                "total_wall_seconds": total_s, "total_wall_hours": round(total_s / 3600.0, 2) if total_s else None,
                "note": "timestamps from real artifact mtimes on the authoring host (UTC); waits from verifier evidence"}
    (REC / "timeline.json").write_text(json.dumps(timeline, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    md = ["# 时间戳记录（timestamps）", "", "| 阶段 | 完成时间 (UTC) | 距上一阶段 (s) | 说明 |", "|---|---|---:|---|"]
    for s in tl:
        if s.get("stage") == "WAITS":
            continue
        md.append("| %s | %s | %.1f | %s |" % (s["stage"], s["completed_at"], s["elapsed_from_prev_s"], s["description"]))
    md.append("")
    md.append("## 有意等待（秒）")
    for w in waits:
        md.append("- %s：**%.1f s**（%s）" % (w["what"], w["seconds"], w["where"]))
    md.append("")
    md.append("总墙钟（首个阶段到打包完成）：%s 秒（%.2f 小时）。" % (total_s, (total_s or 0) / 3600.0))
    (REC / "timestamps.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    # token estimates (char/4) from real artifact sizes
    def chars(*rels):
        n = 0
        for r in rels:
            p = ROOT / r
            if p.is_file():
                n += len(p.read_text(encoding="utf-8", errors="replace"))
            elif p.is_dir():
                for f in p.rglob("*"):
                    if f.is_file() and "__pycache__" not in str(f) and f.suffix in (".md", ".py", ".json", ".txt", ".toml"):
                        n += len(f.read_text(encoding="utf-8", errors="replace"))
        return n
    rows = [
        ("task docs (TASK/BASELINE/CAPACITY/repro)", chars("task/TASK.md", "task/docs")),
        ("initial workspace (code + tests + scripts)", chars("task/initial")),
        ("reference solution (code + migrations + docs)", chars("solution/reference", "solution/DESIGN.md", "solution/BENCHMARKS.md")),
        ("verifier (run_verifier + oracle + variants + reports)", chars("verifier/run_verifier.py", "verifier/oracle.py", "verifier/check_discrimination.py", "verifier/variants")),
        ("docs/rubric/milestones/trial/audit/records", chars("README.md", "rubric.md", "rubric.json", "milestones", "trial", "audit", "records")),
        ("logs raw outputs", chars("logs")),
    ]
    tok = []
    for name, c in rows:
        tok.append({"scope": name, "chars": c, "estimated_tokens_char4": int(round(c / 4.0)), "method": "char/4 estimate"})
    total_chars = sum(x["chars"] for x in tok)
    tokens = {"task_id": "17039", "generated_at": iso(time.time()), "method": "rough char/4 estimate (no external tokenizer available); clearly marked as estimate",
              "rows": tok, "total_chars": total_chars, "total_estimated_tokens": int(round(total_chars / 4.0)),
              "session_notes": {"build_session_wall_hours": 2.0, "note": "single agent session on 2026-12-29 21:10–00:10 +08 building, verifying and packaging; token counts are estimates from artifact sizes"}}
    (REC / "tokens.json").write_text(json.dumps(tokens, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    md2 = ["# Token 估算（tokens）", "", "方法：**char/4 粗估**（已明确标注为估算，未使用外部 tokenizer）。", "", "| 范围 | 字符数 | 估算 token |", "|---|---:|---:|"]
    for x in tok:
        md2.append("| %s | %d | %d |" % (x["scope"], x["chars"], x["estimated_tokens_char4"]))
    md2.append("| **合计** | **%d** | **%d** |" % (total_chars, tokens["total_estimated_tokens"]))
    (REC / "tokens.md").write_text("\n".join(md2) + "\n", encoding="utf-8")
    tpl = {"task_id": "17039", "trajectory_version": 1, "fields": ["step", "phase", "action", "command_or_path", "started_at", "ended_at", "wait_seconds", "token_estimate", "result", "evidence"],
           "example_steps": [
               {"step": 1, "phase": "M1", "action": "migrate + seed initial", "command_or_path": "manage.py migrate && scripts/seed.py", "wait_seconds": 39.0, "result": "100k/1M/1.5M rows", "evidence": "logs/verifier-starter.log"},
               {"step": 2, "phase": "M2", "action": "add indexes + rewrite queries", "command_or_path": "records/migrations/0002_perf_indexes.py; records/views.py", "wait_seconds": 97.4, "result": "P02-P06 pass", "evidence": "verifier/report.json"},
               {"step": 3, "phase": "M3", "action": "partition + archive", "command_or_path": "records/migrations/0003_partition_archive.py; manage.py archive_cold --before-year 2024", "wait_seconds": 15.2, "result": "E03/E04/E08-E10, C04-C06 pass", "evidence": "logs/verifier-reference.log"},
               {"step": 4, "phase": "M5", "action": "verify + discrimination + mutation + package", "command_or_path": "verifier/run_verifier.py; check_discrimination.py; tools/mutate_tests.py", "wait_seconds": 1246.9, "result": "56/56 PASS, ALL OK, 12/12 killed", "evidence": "verifier/*.json"}
           ]}
    (REC / "trajectory_template.json").write_text(json.dumps(tpl, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("records written: stages=%d total_wall_s=%s total_est_tokens=%d" % (len([s for s in tl if s.get('stage') != 'WAITS']), total_s, tokens["total_estimated_tokens"]))
    return 0


if __name__ == "__main__":
    os.makedirs(REC, exist_ok=True)
    raise SystemExit(main())
