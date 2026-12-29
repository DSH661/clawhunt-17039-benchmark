#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Mutation testing for #17039 (12 logic/contract mutants): each mutant is a single-point defect
applied to the reference workspace; the independent verifier is then run on a temp copy and the
mutant is KILLED iff at least one check fails (and the expected failure id is among them).

Usage:
    python tools/mutate_tests.py                # all 12 mutants (EMR_VERIFY_SCALE=small: ~35s each)
    python tools/mutate_tests.py --only M01 M05
    python tools/mutate_tests.py --scale full   # slower, optional
Writes verifier/mutation-report.json and prints one line per mutant.
Note: correctness/logic mutants are validated with EMR_VERIFY_SCALE=small (same schema, 10k/100k rows);
performance/index/partition shortcuts are covered at full scale by discrimination variants S1/S3/S5.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REF = ROOT / "solution" / "reference"
OUT = ROOT / "verifier" / "mutation-report.json"
SKIP = ("__pycache__", "*.pyc", "*.pyo", ".pytest_cache", ".git", ".work", "media", "node_modules")

MUTANTS = [
    ("M01", "records/views.py", "忽略 patient_id 过滤", [('        if patient_id is not None:\n            qs = qs.filter(patient_id=patient_id)\n', '        # M01: ignored patient filter\n')], "G04"),
    ("M02", "records/views.py", "order=asc/desc 反转", [('        order_cols = ("visit_date", "id") if order == "asc" else ("-visit_date", "-id")', '        order_cols = ("-visit_date", "-id") if order == "asc" else ("visit_date", "id")')], "G04"),
    ("M03", "records/views.py", "分页 offset 错位（page+1）", [('        rows = list(qs.select_related("patient").order_by(*order_cols)[(page - 1) * page_size: page * page_size])', '        rows = list(qs.select_related("patient").order_by(*order_cols)[page * page_size: (page + 1) * page_size])')], "G02"),
    ("M04", "records/views.py", "详情检验排序反向", [('    labs = list(LabResult.objects.filter(visit_id=v.id).order_by("-result_at", "-id"))', '    labs = list(LabResult.objects.filter(visit_id=v.id).order_by("result_at", "id"))')], "S02"),
    ("M05", "records/views.py", "删除 labs flag 校验", [('    if flag is not None and flag not in FLAGS:\n        return _err("invalid_parameter", "flag")\n', '    # M05: flag validation removed\n')], "R02"),
    ("M06", "records/views.py", "异常检验包含正常（去掉 exclude N）", [('    qs = LabResult.objects.exclude(flag="N")', '    qs = LabResult.objects.all()')], "G10"),
    ("M07", "records/views.py", "摘要异常数只算 H", [('        cur.execute("SELECT count(*) FROM lab_results WHERE patient_id = %s AND flag <> \'N\'", [pid_i])', '        cur.execute("SELECT count(*) FROM lab_results WHERE patient_id = %s AND flag = \'H\'", [pid_i])')], "G11"),
    ("M08", "records/views.py", "POST 硬编码 visit_year=2025", [('        v = Visit.objects.create(patient_id=patient_id, visit_year=visit_date.year, visit_date=visit_date,', '        v = Visit.objects.create(patient_id=patient_id, visit_year=2025, visit_date=visit_date,')], "G12"),
    ("M09", "records/views.py", "POST 返回 200 而非 201", [('        }}, status=201)', '        }}, status=200)')], "G12"),
    ("M10", "records/views.py", "缺失就诊返回 200 空对象", [('    if v is None:\n        return _err("not_found", "visit not found", 404)\n    labs = list(', '    if v is None:\n        return JsonResponse({"visit": None, "labs": [], "lab_count": 0})\n    labs = list(')], "R03"),
    ("M11", "records/management/commands/archive_cold.py", "归档只删不存", [
        ('            cur.execute("INSERT INTO visits_archive SELECT * FROM visits WHERE visit_year < %s ON CONFLICT (id) DO NOTHING", [y])\n            visits_inserted = cur.rowcount\n', '            visits_inserted = 0  # M11 no copy\n'),
        ('            cur.execute("INSERT INTO lab_results_archive SELECT * FROM lab_results WHERE result_year < %s ON CONFLICT (id) DO NOTHING", [y])\n            labs_inserted = cur.rowcount\n', '            labs_inserted = 0  # M11 no copy\n')], "C04"),
    ("M12", "records/views.py", "放宽 page_size 上限（100→1000）", [('            page_size = _parse_int(request.GET.get("page_size"), "page_size", 20, 1, 100)', '            page_size = _parse_int(request.GET.get("page_size"), "page_size", 20, 1, 1000)')], "R02"),
]


def apply_mutant(ws: Path, rel: str, reps):
    p = ws / rel
    s = p.read_text(encoding="utf-8")
    orig = s
    for old, new in reps:
        if old not in s:
            raise RuntimeError("mutant pattern not found in " + rel + ": " + old[:60])
        s = s.replace(old, new)  # replace all occurrences (e.g. page_size in visits & labs)
    if s == orig:
        raise RuntimeError("mutant produced no change: " + rel)
    p.write_text(s, encoding="utf-8", newline="\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", default=None)
    ap.add_argument("--scale", default="small")
    args = ap.parse_args()
    only = set(args.only or [])
    scale = args.scale
    prev = {}
    if OUT.is_file():
        try:
            prev = {m["id"]: m for m in json.loads(OUT.read_text(encoding="utf-8")).get("mutants", [])}
        except Exception:
            prev = {}
    entries = dict(prev)
    env = dict(os.environ)
    env.update({"PYTHONUTF8": "1", "EMR_VERIFY_SCALE": scale})
    for mid, rel, desc, reps, expect in MUTANTS:
        if only and mid not in only:
            continue
        t0 = time.time()
        tmp = tempfile.mkdtemp(prefix="emr_mut_")
        ws = os.path.join(tmp, "ws")
        shutil.copytree(str(REF), ws, ignore=shutil.ignore_patterns(*SKIP))
        try:
            apply_mutant(Path(ws), rel, reps)
            out = os.path.join(tmp, "report.json")
            r = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "verifier" / "run_verifier.py"), "--target", ws, "--out", out],
                               env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
            rep = json.loads(Path(out).read_text(encoding="utf-8")) if os.path.isfile(out) else None
            if rep is None:
                failed_ids = ["NO_REPORT"]
            else:
                failed_ids = sorted(c["id"] for c in rep["checks"] if not c["ok"])
            killed = len(failed_ids) > 0 and (expect in failed_ids or "NO_REPORT" in failed_ids)
            entries[mid] = {"id": mid, "file": rel, "description": desc, "expected_fail": expect,
                            "killed": killed, "failed_ids": failed_ids, "failed_count": len(failed_ids), "secs": round(time.time() - t0, 1)}
            print(("[KILLED] " if killed else "[ALIVE ] ") + f"{mid} {desc} -> failed={failed_ids[:6]} ({entries[mid]['secs']}s)", flush=True)
        except Exception as e:
            entries[mid] = {"id": mid, "file": rel, "description": desc, "expected_fail": expect, "killed": False,
                            "failed_ids": [], "failed_count": 0, "error": str(e)[:200], "secs": round(time.time() - t0, 1)}
            print(f"[ERROR ] {mid} {desc}: {str(e)[:160]}", flush=True)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        ordered = [entries[k] for k in sorted(entries)]
        killed_n = sum(1 for m in ordered if m.get("killed"))
        report = {"scale": scale, "total": len(ordered), "killed": killed_n, "alive": len(ordered) - killed_n,
                  "ok": len(ordered) == 12 and killed_n == 12, "note": "12 logic/contract mutants on reference; verifier run at EMR_VERIFY_SCALE=" + scale,
                  "mutants": ordered}
        OUT.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    rep = json.loads(OUT.read_text(encoding="utf-8"))
    print(f"mutation: total={rep['total']} killed={rep['killed']} alive={rep['alive']} killed={rep['killed']} alive={rep['alive']}")
    print(f"MUTATION killed={rep['killed']} alive={rep['alive']} (scale={scale})")
    return 0 if rep.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
