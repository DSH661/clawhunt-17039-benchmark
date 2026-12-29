#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Deterministic EMR seed via PostgreSQL COPY (100k patients / 1M visits / 1.5M labs by default).

Usage:
    EMR_DB_NAME=emr_dev python scripts/seed.py                 # full seed (uses settings/env)
    python scripts/seed.py --scale small                       # 2,000 / 10,000 / 20,000 for dev & tests
    python scripts/seed.py --patients 100000 --visits 1000000 --labs 1500000 --truncate
"""
import argparse
import os
import sys
import time
from array import array

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "emr_site.settings")
import django  # noqa: E402
django.setup()
import psycopg  # noqa: E402
from django.conf import settings  # noqa: E402

from scripts import gen_data  # noqa: E402


def dsn():
    db = settings.DATABASES["default"]
    return "postgresql://%s:%s@%s:%s/%s" % (db["USER"], db["PASSWORD"], db["HOST"], db["PORT"], db["NAME"])


def seed(patients, visits, labs, seed_value=gen_data.SEED, truncate=True):
    t0 = time.time()
    conn = psycopg.connect(dsn())
    conn.autocommit = False
    with conn.cursor() as _c:
        _c.execute("SET LOCAL synchronous_commit = off")
    with conn.cursor() as cur:
        if truncate:
            cur.execute("TRUNCATE lab_results, visits, patients, audit_logs RESTART IDENTITY")
        # patients
        with cur.copy("COPY patients (id, mrn, name, gender, birth_year, created_at) FROM STDIN") as cp:
            for row in gen_data.gen_patients(patients, seed_value):
                cp.write_row(row)
        # visits (collect patient_id / visit_year arrays for labs)
        visit_pid = array("i", [0]) * (visits + 1)
        visit_year = array("i", [0]) * (visits + 1)
        with cur.copy("COPY visits (id, patient_id, visit_year, visit_date, department, doctor, diagnosis_code, note, created_at) FROM STDIN") as cp:
            for row in gen_data.gen_visits(visits, patients, seed_value):
                cp.write_row(row)
                visit_pid[row[0]] = row[1]
                visit_year[row[0]] = row[2]
        with cur.copy("COPY lab_results (id, visit_id, patient_id, result_year, test_code, value_num, unit, flag, result_at) FROM STDIN") as cp:
            for row in gen_data.gen_labs(labs, visits, seed_value, visit_pid=visit_pid, visit_year=visit_year):
                cp.write_row(row)
        cur.execute("SELECT setval(pg_get_serial_sequence('patients','id'), %s)", [patients])
        cur.execute("SELECT setval(pg_get_serial_sequence('visits','id'), %s)", [visits])
        cur.execute("SELECT setval(pg_get_serial_sequence('lab_results','id'), %s)", [labs])
        cur.execute("ANALYZE patients")
        cur.execute("ANALYZE visits")
        cur.execute("ANALYZE lab_results")
    conn.commit()
    conn.close()
    return round(time.time() - t0, 1)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scale", choices=["small", "full"], default="full")
    ap.add_argument("--patients", type=int, default=None)
    ap.add_argument("--visits", type=int, default=None)
    ap.add_argument("--labs", type=int, default=None)
    ap.add_argument("--seed", type=int, default=gen_data.SEED)
    ap.add_argument("--no-truncate", action="store_true")
    args = ap.parse_args()
    if args.scale == "small":
        defaults = (2000, 10000, 20000)
    else:
        defaults = (gen_data.PATIENTS, gen_data.VISITS, gen_data.LABS)
    p = args.patients or defaults[0]
    v = args.visits or defaults[1]
    l = args.labs or defaults[2]
    secs = seed(p, v, l, args.seed, truncate=not args.no_truncate)
    print("seed: OK patients=%d visits=%d labs=%d secs=%.1f" % (p, v, l, secs))


if __name__ == "__main__":
    main()
