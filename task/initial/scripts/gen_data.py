#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic synthetic EMR data generator (no real patients; 100% synthetic).

Usage:
    python scripts/gen_data.py --check     # verify deterministic sample digests (no DB / no files)
    python scripts/gen_data.py --stats     # print plan (counts, year distribution)
Shared by scripts/seed.py (COPY into PostgreSQL) and scripts/bench.py.
"""
import argparse
import hashlib
import json
import os
import sys

SEED = 20260227
PATIENTS = 100000
VISITS = 1000000
LABS = 1500000
YEARS = [2021, 2022, 2023, 2024, 2025, 2026]
YEAR_WEIGHTS = [8, 14, 18, 20, 20, 20]          # cumulative 8,22,40,60,80,100
DAYS_IN_MONTH = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
DEPARTMENTS = ["内科", "外科", "儿科", "心内科", "神经内科", "骨科", "呼吸科", "消化科"]
DOCTORS = ["医生甲", "医生乙", "医生丙", "医生丁", "医生戊", "医生己", "医生庚", "医生辛", "医生壬", "医生癸", "医生子", "医生丑"]
DIAGNOSES = ["I10", "E11.9", "J45.9", "K21.9", "M54.5", "N18.3", "I25.1", "J18.9", "K35.8", "R51"]
TESTS = ["HGB", "WBC", "PLT", "GLU", "CRP", "ALT", "AST", "CREA", "TSH", "K"]
UNITS = {"HGB": "g/L", "WBC": "10^9/L", "PLT": "10^9/L", "GLU": "mmol/L", "CRP": "mg/L", "ALT": "U/L", "AST": "U/L", "CREA": "umol/L", "TSH": "mIU/L", "K": "mmol/L"}
SURNAMES = ["赵", "钱", "孙", "李", "周", "吴", "郑", "王", "冯", "陈", "褚", "卫", "蒋", "沈", "韩", "杨"]
GIVENS = ["安", "柏", "晨", "冬", "恩", "方", "光", "海", "嘉", "康", "乐", "明", "宁", "平", "清", "然"]
NOTE_SNIPPETS = ["", "", "", "复诊", "随访", "复查", "初诊", "转诊"]
TS = "2026-01-01 00:00:00"


class Rng:
    """mulberry32 (uint32) — deterministic across Python versions."""
    def __init__(self, seed):
        self.s = seed & 0xFFFFFFFF

    def u32(self):
        self.s = (self.s + 0x6D2B79F5) & 0xFFFFFFFF
        t = self.s
        t = ((t ^ (t >> 15)) * ((t | 1) & 0xFFFFFFFF)) & 0xFFFFFFFF
        t2 = ((t ^ (t >> 7)) * ((t | 61) & 0xFFFFFFFF)) & 0xFFFFFFFF
        t = (t ^ ((t + t2) & 0xFFFFFFFF)) & 0xFFFFFFFF
        return (t ^ (t >> 14)) & 0xFFFFFFFF

    def rand_int(self, n):
        return (self.u32() * n) // 4294967296

    def pick(self, seq):
        return seq[self.rand_int(len(seq))]

    def weighted_year(self):
        r = self.rand_int(100)
        acc = 0
        for y, w in zip(YEARS, YEAR_WEIGHTS):
            acc += w
            if r < acc:
                return y
        return YEARS[-1]


def _days_in_month(y, m):
    if m == 2 and (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)):
        return 29
    return DAYS_IN_MONTH[m - 1]


def gen_patients(n, seed=SEED):
    rng = Rng(seed ^ 0x51A7)
    for i in range(1, n + 1):
        name = SURNAMES[(i * 7 + rng.rand_int(16)) % 16] + GIVENS[(i * 11 + rng.rand_int(16)) % 16]
        gender = "M" if (i % 2 == 1) else "F"
        birth_year = 1930 + rng.rand_int(91)
        yield (i, "MRN%08d" % i, name, gender, birth_year, TS)


def gen_visits(n, n_patients=PATIENTS, seed=SEED):
    rng = Rng(seed ^ 0x7E57)
    for i in range(1, n + 1):
        pid = 1 + rng.rand_int(n_patients)
        year = rng.weighted_year()
        month = 1 + rng.rand_int(12)
        day = 1 + rng.rand_int(_days_in_month(year, month))
        dept = rng.pick(DEPARTMENTS)
        doctor = rng.pick(DOCTORS)
        diag = rng.pick(DIAGNOSES)
        note = rng.pick(NOTE_SNIPPETS)
        yield (i, pid, year, "%04d-%02d-%02d" % (year, month, day), dept, doctor, diag, note, TS)


def gen_labs(n, n_visits=VISITS, seed=SEED, visit_pid=None, visit_year=None):
    """Labs reference visits by id; seed.py passes arrays for patient_id/result_year of visits."""
    rng = Rng(seed ^ 0x1AB5)
    for i in range(1, n + 1):
        if visit_pid is not None:
            vid = 1 + rng.rand_int(n_visits)
            pid = visit_pid[vid]
            year = visit_year[vid]
        else:
            vid = 1 + ((i * 7919) % n_visits)
            pid = None
            year = 2025
        code = rng.pick(TESTS)
        val = rng.rand_int(20000) / 100.0
        if code in ("HGB", "GLU", "CRP", "ALT", "AST", "CREA", "TSH"):
            val = round(val * 1.2, 2)
        r = rng.rand_int(100)
        flag = "H" if r < 6 else ("L" if r < 12 else "N")
        month = 1 + rng.rand_int(12)
        day = 1 + rng.rand_int(_days_in_month(year, month))
        hh = rng.rand_int(24)
        mm = rng.rand_int(60)
        ss = rng.rand_int(60)
        at = "%04d-%02d-%02d %02d:%02d:%02d" % (year, month, day, hh, mm, ss)
        yield (i, vid, pid, year, code, "%.2f" % val, UNITS[code], flag, at)


def sample_digest():
    out = {}
    h = hashlib.sha256()
    for row in gen_patients(200):
        h.update(("|".join(str(x) for x in row) + "\n").encode("utf-8"))
    out["patients_200"] = h.hexdigest()[:16]
    h = hashlib.sha256()
    for row in gen_visits(200):
        h.update(("|".join(str(x) for x in row) + "\n").encode("utf-8"))
    out["visits_200"] = h.hexdigest()[:16]
    h = hashlib.sha256()
    for row in gen_labs(200, n_visits=1000, visit_pid=None, visit_year=None):
        h.update(("|".join("" if x is None else str(x) for x in row) + "\n").encode("utf-8"))
    out["labs_200"] = h.hexdigest()[:16]
    return out


EXPECTED = {"patients_200": "c56b6046efe190ff", "visits_200": "7c6cbc8edaa58411", "labs_200": "a2b4e403f5bc3d84"}


def main():
    ap = argparse.ArgumentParser(description="Deterministic synthetic EMR data generator")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--stats", action="store_true")
    args = ap.parse_args()
    if args.check:
        got = sample_digest()
        exp = json.load(open(__file__.replace("gen_data.py", "gen_data_goldens.json"), encoding="utf-8")) if os.path.exists(__file__.replace("gen_data.py", "gen_data_goldens.json")) else EXPECTED
        ok = got == exp
        print(json.dumps({"digest": got, "expected": exp, "ok": ok}, ensure_ascii=False))
        print("gen_data --check: " + ("OK" if ok else "FAILED"))
        return 0 if ok else 1
    print(json.dumps({"seed": SEED, "patients": PATIENTS, "visits": VISITS, "labs": LABS, "years": dict(zip(YEARS, YEAR_WEIGHTS))}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
