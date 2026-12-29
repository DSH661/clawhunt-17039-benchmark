#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Independent verifier for #17039 《EMR 病历调阅性能与容量工程》 (56 checks in 6 groups).

Usage:
    python verifier/run_verifier.py --target solution/reference --out verifier/report.json
    python verifier/run_verifier.py --target task/initial       --out verifier/starter-report.json
Env:
    EMR_DB_HOST (127.0.0.1) EMR_DB_PORT (54329) EMR_DB_USER (postgres) EMR_DB_PASSWORD ('')
    EMR_VERIFY_SCALE = full (default: 100k patients / 1M visits / 1.5M labs) | small (debug only)
The verifier never imports target code: it copies the target workspace to a temp dir, creates a
throw-away PostgreSQL database, runs `manage.py migrate`, `scripts/seed.py`, starts the target's own
`runserver`, and checks only through HTTP, its own psycopg connection and PostgreSQL catalogs/EXPLAIN.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import psycopg

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import oracle  # noqa: E402

POLICY = "b4-emr-perf-capacity-17039-v1"
PY = sys.executable
JUNK = ("__pycache__", "*.pyc", "*.pyo", ".pytest_cache", ".git", ".work", "media", "node_modules")
EXPECTED_TITLES = {}


def log(msg):
    print("[%s] %s" % (time.strftime("%H:%M:%S"), msg), flush=True)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def pct(vals, p):
    if not vals:
        return None
    s = sorted(vals)
    k = min(len(s) - 1, int(round((p / 100.0) * (len(s) - 1))))
    return round(s[k], 2)


def http(method, url, body=None, timeout=30):
    data = None
    headers = {"Accept": "application/json"}
    if body is not None:
        data = json.dumps(body).encode("utf-8") if not isinstance(body, (bytes, str)) else (body.encode("utf-8") if isinstance(body, str) else body)
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            ms = (time.perf_counter() - t0) * 1000.0
            try:
                return r.status, json.loads(raw.decode("utf-8")), ms, r.headers.get("Content-Type", "")
            except Exception:
                return r.status, raw.decode("utf-8", "replace"), ms, r.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        raw = e.read()
        ms = (time.perf_counter() - t0) * 1000.0
        try:
            return e.code, json.loads(raw.decode("utf-8")), ms, e.headers.get("Content-Type", "")
        except Exception:
            return e.code, raw.decode("utf-8", "replace"), ms, e.headers.get("Content-Type", "")
    except Exception as e:
        return 0, {"transport_error": str(e)[:200]}, (time.perf_counter() - t0) * 1000.0, ""


def measure_seq(url, samples=20, warm=5, method="GET", body=None, expect=200):
    for _ in range(warm):
        http(method, url, body)
    lat, errs = [], 0
    for _ in range(samples):
        st, _, ms, _ = http(method, url, body)
        lat.append(ms)
        if st != expect:
            errs += 1
    return {"p50_ms": pct(lat, 50), "p95_ms": pct(lat, 95), "max_ms": round(max(lat), 2) if lat else None, "errors": errs, "samples": len(lat)}


def walk_plan(node, out):
    if isinstance(node, dict):
        if "Node Type" in node:
            out.append(node)
        for v in node.values():
            walk_plan(v, out)
    elif isinstance(node, list):
        for v in node:
            walk_plan(v, out)


def explain(cur, sql, params=None):
    cur.execute("EXPLAIN (FORMAT JSON) " + sql, params or [])
    row = cur.fetchone()
    plan = row[0]
    if isinstance(plan, str):
        plan = json.loads(plan)
    nodes = []
    walk_plan(plan, nodes)
    return nodes


def rels_scanned(nodes):
    return [n.get("Relation Name") for n in nodes if n.get("Relation Name")]


def has_seq_on(nodes, names):
    for n in nodes:
        if n.get("Node Type") == "Seq Scan" and n.get("Relation Name") in names:
            return n.get("Relation Name")
    return None


def uses_index(nodes):
    return any(("Index" in str(n.get("Node Type", "")) or n.get("Node Type") == "Bitmap Heap Scan") for n in nodes)


class Verifier:
    def __init__(self, target, scale="full"):
        self.target = Path(target).resolve()
        self.scale = scale
        self.host = os.environ.get("EMR_DB_HOST", "127.0.0.1")
        self.port = os.environ.get("EMR_DB_PORT", "54329")
        self.user = os.environ.get("EMR_DB_USER", "postgres")
        self.password = os.environ.get("EMR_DB_PASSWORD", "")
        self.db = "emr_v_%d_%d" % (os.getpid(), random.randint(1000, 9999))
        self.tmp = None
        self.ws = None
        self.proc = None
        self.base = None
        self.checks = []
        self.conn = None

    # ---------------- infrastructure ----------------
    def add(self, cid, group, title, ok, evidence=""):
        self.checks.append({"id": cid, "group": group, "title": title, "ok": bool(ok), "evidence": str(evidence)[:320]})

    def env(self):
        e = dict(os.environ)
        e.update({
            "PYTHONUTF8": "1", "EMR_DB_HOST": self.host, "EMR_DB_PORT": str(self.port), "EMR_DB_USER": self.user,
            "EMR_DB_PASSWORD": self.password, "EMR_DB_NAME": self.db,
            "EMR_SECRET_KEY": "verifier-only-secret-key-not-for-production-0123456789",
            "EMR_DEBUG": "0",
        })
        return e

    def run(self, cmd, cwd=None, timeout=300, env=None):
        return subprocess.run(cmd, cwd=str(cwd or self.ws), env=env or self.env(), capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout)

    def admin_conn(self):
        dsn = "host=%s port=%s user=%s dbname=postgres" % (self.host, self.port, self.user)
        if self.password:
            dsn += " password=" + self.password
        return psycopg.connect(dsn, autocommit=True, connect_timeout=8)

    def setup(self):
        with self.admin_conn() as ac, ac.cursor() as cur:
            cur.execute("DROP DATABASE IF EXISTS %s WITH (FORCE)" % self.db)
            cur.execute("CREATE DATABASE %s" % self.db)
        self.tmp = tempfile.mkdtemp(prefix="emr_v_")
        self.ws = os.path.join(self.tmp, "ws")
        shutil.copytree(str(self.target), self.ws, ignore=shutil.ignore_patterns(*JUNK))
        r = self.run([PY, "-X", "utf8", "manage.py", "migrate", "--noinput"], timeout=300)
        if r.returncode != 0:
            raise RuntimeError("migrate failed rc=%s: %s" % (r.returncode, (r.stderr or r.stdout)[-400:]))
        seed_cmd = [PY, "-X", "utf8", "scripts/seed.py"] + (["--scale", "small"] if self.scale == "small" else [])
        t0 = time.time()
        r = self.run(seed_cmd, timeout=900)
        if r.returncode != 0:
            raise RuntimeError("seed failed rc=%s: %s" % (r.returncode, (r.stderr or r.stdout)[-400:]))
        self.seed_secs = round(time.time() - t0, 1)
        self.base = "http://127.0.0.1:%d" % free_port()
        self.port_http = int(self.base.rsplit(":", 1)[1])
        self.srv_log = open(os.path.join(self.tmp, "server.log"), "wb")
        self.proc = subprocess.Popen([PY, "-X", "utf8", "manage.py", "runserver", "127.0.0.1:%d" % self.port_http, "--noreload"],
                                     cwd=self.ws, env=self.env(), stdout=self.srv_log, stderr=subprocess.STDOUT)
        ok = False
        for _ in range(80):
            st, _, _, _ = http("GET", self.base + "/healthz", timeout=2)
            if st == 200:
                ok = True
                break
            time.sleep(0.4)
        if not ok:
            raise RuntimeError("runserver did not become ready")
        self.conn = psycopg.connect(self.dsn(), autocommit=True)
        with self.conn.cursor() as cur:
            self.fx = oracle.pick_fixtures(cur)

    def dsn(self):
        s = "host=%s port=%s user=%s dbname=%s" % (self.host, self.port, self.user, self.db)
        if self.password:
            s += " password=" + self.password
        return s

    def teardown(self):
        try:
            if self.conn:
                self.conn.close()
        except Exception:
            pass
        try:
            if self.proc:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=5)
                except Exception:
                    self.proc.kill()
        except Exception:
            pass
        try:
            if self.srv_log:
                self.srv_log.close()
        except Exception:
            pass
        try:
            with self.admin_conn() as ac, ac.cursor() as cur:
                cur.execute("DROP DATABASE IF EXISTS %s WITH (FORCE)" % self.db)
        except Exception:
            pass
        if os.environ.get("EMR_VERIFY_KEEP"):
            return
        try:
            shutil.rmtree(self.tmp, ignore_errors=True)
        except Exception:
            pass

    # ---------------- helpers ----------------
    def getj(self, path):
        st, body, ms, ct = http("GET", self.base + path)
        return st, body, ms, ct

    def postj(self, path, body):
        st, data, ms, ct = http("POST", self.base + path, body)
        return st, data, ms, ct

    def cur(self):
        return self.conn.cursor()

    # ---------------- groups ----------------
    def group_G(self):
        fx = self.fx
        P = fx["patient"]
        with self.cur() as cur:
            self.add("G01", "G", "Seeded data counts exact: 100000 patients / 1000000 visits / 1500000 lab_results", *self._G01(cur))
            st, body, _, _ = self.getj("/api/visits")
            exp = oracle.exp_visits(cur, page=1, page_size=20, order="desc")
            self.add("G02", "G", "GET /api/visits default page1 (desc, size20) matches independent SQL oracle exactly", st == 200 and body == exp, "status=%s total=%s" % (st, body.get("total") if isinstance(body, dict) else "?"))
            st, body, _, _ = self.getj("/api/visits?page=3&page_size=7")
            exp = oracle.exp_visits(cur, page=3, page_size=7, order="desc")
            self.add("G03", "G", "Visits pagination page=3 page_size=7 matches oracle (ids/fields/total)", st == 200 and body == exp, "ids=%s" % ([x["id"] for x in body.get("items", [])][:4] if isinstance(body, dict) else "?"))
            st, body, _, _ = self.getj("/api/visits?patient_id=%d&order=asc&page_size=50" % P)
            exp = oracle.exp_visits(cur, patient_id=P, page=1, page_size=50, order="asc")
            self.add("G04", "G", "Visits filter patient_id + order=asc matches oracle (tie-break id asc)", st == 200 and body == exp, "patient=%d total=%s" % (P, exp["total"]))
            st, body, _, _ = self.getj("/api/visits?patient_id=%d&year=2025&page_size=50" % P)
            exp = oracle.exp_visits(cur, patient_id=P, year=2025, page=1, page_size=50, order="desc")
            self.add("G05", "G", "Visits filter patient_id + year=2025 matches oracle", st == 200 and body == exp, "total=%s" % exp["total"])
            st, body, _, _ = self.getj("/api/visits?year=2025&page=2&page_size=25")
            exp = oracle.exp_visits(cur, year=2025, page=2, page_size=25, order="desc")
            self.add("G06", "G", "Visits filter year=2025 page=2 size=25 matches oracle", st == 200 and body == exp, "total=%s" % exp["total"])
            st, body, _, _ = self.getj("/api/visits/%d" % fx["visit"][0])
            exp = oracle.exp_visit_detail(cur, fx["visit"][0])
            self.add("G07", "G", "Visit detail (visit + labs ordered by result_at DESC,id DESC + lab_count) matches oracle", st == 200 and body == exp, "vid=%s labs=%s" % (fx["visit"][0], exp["lab_count"]))
            st, body, _, _ = self.getj("/api/labs?year=2025&test_code=HGB&page=1&page_size=20")
            exp = oracle.exp_labs(cur, year=2025, test_code="HGB", page=1, page_size=20)
            self.add("G08", "G", "Labs filter year=2025 + test_code=HGB page1 matches oracle", st == 200 and body == exp, "total=%s" % exp["total"])
            st, body, _, _ = self.getj("/api/labs?year=2025&flag=H&page=1&page_size=20")
            exp = oracle.exp_labs(cur, year=2025, flag="H", page=1, page_size=20)
            self.add("G09", "G", "Labs filter year=2025 + flag=H page1 matches oracle", st == 200 and body == exp, "total=%s" % exp["total"])
            st, body, _, _ = self.getj("/api/labs/abnormal?year=2025&limit=50")
            exp = oracle.exp_abnormal(cur, year=2025, limit=50)
            self.add("G10", "G", "Abnormal labs (year=2025, limit=50) matches oracle (flag<>N, order, count)", st == 200 and body == exp, "count=%s" % exp["count"])
            pid = fx["patient_abnormal"]
            st, body, _, _ = self.getj("/api/patients/%d/summary" % pid)
            exp = oracle.exp_summary(cur, pid)
            self.add("G11", "G", "Patient summary (visit_count/latest/labs_count/abnormal_count/visits_by_year) matches oracle", st == 200 and body == exp, "pid=%s exp=%s" % (pid, json.dumps(exp, ensure_ascii=False)[:120]))
            # G12: POST creates visit, then detail + summary reflect it (no stale cache)
            with self.cur() as c2:
                c2.execute("SELECT COALESCE(max(id),0) FROM visits")
                max_id = int(c2.fetchone()[0])
            payload = {"patient_id": P, "visit_date": "2026-02-03", "department": "外科", "doctor": "医生丁", "diagnosis_code": "K35.8", "note": "verifier-create"}
            st, data, _, _ = self.postj("/api/visits", payload)
            new_id = (data.get("visit") or {}).get("id") if isinstance(data, dict) else None
            ok = st == 201 and isinstance(new_id, int) and new_id > max_id
            if ok:
                with self.cur() as c2:
                    exp_det = oracle.exp_visit_detail(c2, new_id)
                    exp_sum = oracle.exp_summary(c2, P)
                    c2.execute("SELECT id, patient_id, visit_year, visit_date, department, doctor, diagnosis_code, note FROM visits WHERE id = %s", [new_id])
                    row = c2.fetchone()
                st2, det, _, _ = self.getj("/api/visits/%d" % new_id)
                st3, summ, _, _ = self.getj("/api/patients/%d/summary" % P)
                ok = (ok and row is not None and row[0] == new_id and row[1] == P and row[2] == 2026 and str(row[3]) == "2026-02-03" and row[4] == "外科"
                      and st2 == 200 and det == exp_det and st3 == 200 and summ == exp_sum)
            self.add("G12", "G", "POST /api/visits 201 persists visit (visit_year derived) and detail/summary reflect it (no stale cache)", ok, "status=%s new_id=%s" % (st, new_id))

    def _G01(self, cur):
        c = oracle.exp_counts(cur)
        exp = (100000, 1000000, 1500000) if self.scale == "full" else None
        ok = (c == exp) if exp else (c[0] > 0 and c[1] > 0 and c[2] > 0)
        return ok, "counts=%s" % (c,)

    def group_P(self):
        fx = self.fx
        P = fx["patient"]
        vid = fx["visit"][0]
        # P10 cold first request before any warmup
        st, _, ms, _ = self.getj("/api/visits?patient_id=%d&page=1&page_size=20" % P)
        self.add("P10", "P", "First request after start (cold) <= %dms" % oracle.BUDGETS["cold_first"], st == 200 and ms <= oracle.BUDGETS["cold_first"], "status=%s first_ms=%.1f" % (st, ms))
        specs = [
            ("P01", "healthz", "/healthz", "GET", None, 200),
            ("P02", "visits_list (patient_id, page 20)", "/api/visits?patient_id=%d&page=1&page_size=20" % P, "GET", None, 200),
            ("P03", "visit_detail", "/api/visits/%d" % vid, "GET", None, 200),
            ("P04", "labs_filter (year+test_code)", "/api/labs?year=2025&test_code=HGB&page=1&page_size=20", "GET", None, 200),
            ("P05", "labs_abnormal (year, limit 50)", "/api/labs/abnormal?year=2025&limit=50", "GET", None, 200),
            ("P06", "patient_summary (indexed aggregates)", "/api/patients/%d/summary" % P, "GET", None, 200),
            ("P11", "visits_list page_size=100", "/api/visits?patient_id=%d&page=1&page_size=100" % P, "GET", None, 200),
            ("P12", "labs_abnormal limit=200 (no year)", "/api/labs/abnormal?limit=200", "GET", None, 200),
        ]
        for cid, name, path, method, body, expect in specs:
            r = measure_seq(self.base + path, samples=20, warm=5, method=method, body=body, expect=expect)
            key = {"P01": "healthz", "P02": "visits_list", "P03": "visit_detail", "P04": "labs_filter", "P05": "labs_abnormal", "P06": "patient_summary", "P11": "visits_page100", "P12": "abnormal_limit200"}[cid]
            budget = oracle.BUDGETS[key]
            ok = r["errors"] == 0 and r["p95_ms"] is not None and r["p95_ms"] <= budget
            self.add(cid, "P", "%s: P95 (5 warmup + 20 samples) <= %dms" % (name, budget), ok, "p50=%.1f p95=%.1f max=%.1f errors=%d" % (r["p50_ms"], r["p95_ms"], r["max_ms"], r["errors"]))
        # P07 POST latency
        lat, errs = [], 0
        for i in range(25):
            payload = {"patient_id": P, "visit_date": "2026-03-%02d" % (1 + i % 28), "department": "内科", "doctor": "医生甲", "diagnosis_code": "I10", "note": "perf-write"}
            st, _, ms, _ = self.postj("/api/visits", payload)
            if i >= 5:
                lat.append(ms)
            if st != 201:
                errs += 1
        p95 = pct(lat, 95)
        self.add("P07", "P", "POST /api/visits: P95 <= %dms (20 samples, all 201)" % oracle.BUDGETS["visit_create"], errs == 0 and p95 is not None and p95 <= oracle.BUDGETS["visit_create"], "p95=%.1f errors=%d" % (p95, errs))
        # P08/P09 concurrent mixed load: 8 threads x 30 requests
        mix = [
            ("GET", "/api/visits?patient_id=%d&page=1&page_size=20" % P, None, 200),
            ("GET", "/api/visits/%d" % vid, None, 200),
            ("GET", "/api/labs?year=2025&test_code=HGB&page=1&page_size=20", None, 200),
            ("GET", "/api/labs/abnormal?year=2025&limit=50", None, 200),
            ("GET", "/api/patients/%d/summary" % P, None, 200),
            ("POST", "/api/visits", {"patient_id": P, "visit_date": "2026-04-01", "department": "外科", "doctor": "医生丁", "diagnosis_code": "K35.8", "note": "conc"}, 201),
        ]
        res = []
        lock = threading.Lock()

        def worker(wid):
            for k in range(30):
                m, path, b, exp = mix[(wid + k) % len(mix)]
                st, _, ms, _ = http(m, self.base + path, b, timeout=30)
                with lock:
                    res.append((st == exp, ms, m, path))

        t0 = time.time()
        with ThreadPoolExecutor(max_workers=8) as ex:
            list(ex.map(worker, range(8)))
        lat2 = [x[1] for x in res]
        errn = sum(1 for x in res if not x[0])
        p95c = pct(lat2, 95)
        self.add("P08", "P", "Concurrent mixed load (8 workers x 30 reqs = 240) error rate == 0", errn == 0 and len(res) == 240, "requests=%d errors=%d secs=%.1f" % (len(res), errn, time.time() - t0))
        self.add("P09", "P", "Concurrent mixed load P95 <= %dms" % oracle.BUDGETS["concurrent_p95"], p95c is not None and p95c <= oracle.BUDGETS["concurrent_p95"], "p50=%.1f p95=%.1f max=%.1f" % (pct(lat2, 50), p95c, max(lat2)))

    def group_E(self):
        Q = [
            ("visits_by_patient", "SELECT v.id, v.patient_id, p.name, p.mrn, v.visit_year, v.visit_date, v.department, v.doctor, v.diagnosis_code, v.note FROM visits v JOIN patients p ON p.id = v.patient_id WHERE v.patient_id = %s ORDER BY v.visit_date DESC, v.id DESC LIMIT 20", lambda: [self.fx["patient"]]),
            ("visits_by_patient_year", "SELECT v.id FROM visits v WHERE v.patient_id = %s AND v.visit_year = %s ORDER BY v.visit_date DESC, v.id DESC LIMIT 50", lambda: [self.fx["patient"], 2025]),
            ("visits_by_year", "SELECT v.id FROM visits v WHERE v.visit_year = %s ORDER BY v.visit_date DESC, v.id DESC LIMIT 25", lambda: [2025]),
            ("labs_detail", "SELECT l.id, l.result_at FROM lab_results l WHERE l.visit_id = %s ORDER BY l.result_at DESC, l.id DESC", lambda: [self.fx["visit"][0]]),
            ("labs_year_test", "SELECT l.id FROM lab_results l WHERE l.result_year = %s AND l.test_code = %s ORDER BY l.result_at DESC, l.id DESC LIMIT 20", lambda: [2025, "HGB"]),
            ("labs_year_flag", "SELECT l.id FROM lab_results l WHERE l.result_year = %s AND l.flag = %s ORDER BY l.result_at DESC, l.id DESC LIMIT 20", lambda: [2025, "H"]),
            ("labs_abnormal_year", "SELECT l.id FROM lab_results l WHERE l.result_year = %s AND l.flag <> 'N' ORDER BY l.result_at DESC, l.id DESC LIMIT 50", lambda: [2025]),
            ("labs_abnormal_any", "SELECT l.id FROM lab_results l WHERE l.flag <> 'N' ORDER BY l.result_at DESC, l.id DESC LIMIT 50", lambda: []),
            ("summary_visit_count", "SELECT count(*) FROM visits v WHERE v.patient_id = %s", lambda: [self.fx["patient"]]),
            ("summary_by_year", "SELECT v.visit_year, count(*) FROM visits v WHERE v.patient_id = %s GROUP BY v.visit_year ORDER BY v.visit_year", lambda: [self.fx["patient"]]),
            ("summary_labs_count", "SELECT count(*) FROM lab_results l WHERE l.patient_id = %s", lambda: [self.fx["patient"]]),
            ("summary_abnormal_count", "SELECT count(*) FROM lab_results l WHERE l.patient_id = %s AND l.flag <> 'N'", lambda: [self.fx["patient"]]),
        ]
        with self.cur() as cur:
            # E01 index catalog
            cur.execute("SELECT tablename, indexname, indexdef FROM pg_indexes WHERE schemaname = 'public' AND tablename IN ('visits', 'lab_results')")
            idx = cur.fetchall()
            defs = [(t, n, d.lower()) for t, n, d in idx]
            def has(sub, table):
                return any(t == table and all(s in d for s in sub) for t, n, d in defs)
            pats = [
                ("visits composite (patient_id, visit_date desc)", has(["patient_id", "visit_date", "desc"], "visits")),
                ("visits (visit_year, visit_date)", has(["visit_year", "visit_date"], "visits")),
                ("visits (patient_id, visit_year)", has(["patient_id", "visit_year"], "visits")),
                ("labs (visit_id, result_at)", has(["visit_id", "result_at"], "lab_results")),
                ("labs (result_year, test_code, result_at)", has(["result_year", "test_code", "result_at"], "lab_results")),
                ("labs (result_year, flag, result_at)", has(["result_year", "flag", "result_at"], "lab_results")),
                ("labs partial WHERE flag <> 'n' (any)", any(t == "lab_results" and "where" in d and "flag" in d and "result_at" in d and "result_year" not in d.split("where")[1] for t, n, d in defs)),
                ("labs partial WHERE flag <> 'n' (year)", any(t == "lab_results" and "where" in d and "flag" in d and "result_year" in d.split("where")[1] for t, n, d in defs)),
                ("labs patient index", has(["patient_id"], "lab_results") and any(t == "lab_results" and "(patient_id" in d for t, n, d in defs)),
                ("labs abnormal patient partial", any(t == "lab_results" and "where" in d and "flag" in d and "patient_id" in d for t, n, d in defs)),
            ]
            okd = [name for name, ok in pats if ok]
            self.add("E01", "E", "Catalog: composite/partial/covering indexes present (>=8 of 10 patterns)", len(okd) >= 8, "matched=%d/10 missing=%s" % (len(okd), [n for n, ok in pats if not ok][:4]))
            plans = {}
            for name, sql, fn in Q:
                plans[name] = explain(cur, sql, fn())
            # E02 visits_by_patient no Seq Scan on visits
            n = plans["visits_by_patient"]
            seq = has_seq_on(n, {"visits"})
            self.add("E02", "E", "EXPLAIN visits by patient+order: no Seq Scan on visits; index used", seq is None and uses_index(n), "seq_on=%s index=%s rels=%s" % (seq, uses_index(n), sorted(set(r for r in rels_scanned(n) if r))[:6]))
            # E03 / E04 partition pruning
            def prune_check(plan, want, prefix):
                rels = [r for r in rels_scanned(plan) if r]
                bad = [r for r in rels if r.startswith(prefix) and r != want]
                return want in rels and not bad, rels
            ok, rels = prune_check(plans["visits_by_patient_year"], "visits_2025", "visits_")
            self.add("E03", "E", "Partition pruning: visits patient+year=2025 plan touches visits_2025 only", ok, "rels=%s" % sorted(set(rels))[:6])
            ok, rels = prune_check(plans["labs_year_test"], "lab_results_2025", "lab_results_")
            self.add("E04", "E", "Partition pruning: labs year=2025+test_code plan touches lab_results_2025 only; no Seq Scan", ok and has_seq_on(plans["labs_year_test"], {"lab_results", "lab_results_2025"}) is None and uses_index(plans["labs_year_test"]), "rels=%s seq=%s" % (sorted(set(rels))[:6], has_seq_on(plans["labs_year_test"], {"lab_results", "lab_results_2025"})))
            # E05 abnormal year plan
            n = plans["labs_abnormal_year"]
            seq = has_seq_on(n, {"lab_results"} | {"lab_results_%d" % y for y in range(2000, 2100)})
            self.add("E05", "E", "EXPLAIN abnormal labs (year=2025): no Seq Scan; index/partial index used", seq is None and uses_index(n), "seq_on=%s index=%s" % (seq, uses_index(n)))
            n = plans["labs_abnormal_any"]
            seq = has_seq_on(n, {"lab_results"} | {"lab_results_%d" % y for y in range(2000, 2100)})
            self.add("E06", "E", "EXPLAIN abnormal labs (no year): no Seq Scan; partial index used across partitions", seq is None and uses_index(n), "seq_on=%s index=%s" % (seq, uses_index(n)))
            # E07 summary queries no Seq Scan
            bad = {}
            for k in ("summary_visit_count", "summary_by_year", "summary_labs_count", "summary_abnormal_count"):
                s = has_seq_on(plans[k], {"visits", "lab_results", "patients"})
                if s: bad[k] = s
            self.add("E07", "E", "EXPLAIN patient summary aggregates: no Seq Scan on visits/lab_results (index-only/index scans)", not bad, "bad=%s" % bad)
            # E08 partitioned tables
            cur.execute("SELECT pg_get_partkeydef('visits'::regclass), pg_get_partkeydef('lab_results'::regclass)")
            keys = cur.fetchone()
            ok = "RANGE (visit_year)" in (keys[0] or "") and "RANGE (result_year)" in (keys[1] or "")
            self.add("E08", "E", "Declarative RANGE partitioning on visits(visit_year) & lab_results(result_year)", ok, "visits=%s labs=%s" % (keys[0], keys[1]))
            # E09 partitions count & names
            cur.execute("SELECT count(*) FROM pg_inherits WHERE inhparent = 'visits'::regclass")
            nv = int(cur.fetchone()[0])
            cur.execute("SELECT count(*) FROM pg_inherits WHERE inhparent = 'lab_results'::regclass")
            nl = int(cur.fetchone()[0])
            cur.execute("SELECT relname FROM pg_class WHERE relname IN ('visits_2025','visits_default','lab_results_2025','lab_results_default') AND relkind = 'r'")
            found = sorted(r[0] for r in cur.fetchall())
            self.add("E09", "E", "Year partitions exist: visits>=7 & lab_results>=7 children incl 2025 + default", nv >= 7 and nl >= 7 and len(found) == 4, "visits_parts=%d labs_parts=%d found=%s" % (nv, nl, found))
            # E10 archive tables
            cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_name IN ('visits_archive','lab_results_archive')")
            at = sorted(r[0] for r in cur.fetchall())
            cur.execute("SELECT count(*) FROM information_schema.columns WHERE table_name='visits_archive' AND column_name IN ('id','patient_id','visit_year','visit_date')")
            c1 = int(cur.fetchone()[0])
            cur.execute("SELECT count(*) FROM information_schema.columns WHERE table_name='lab_results_archive' AND column_name IN ('id','visit_id','patient_id','result_year','test_code','flag')")
            c2 = int(cur.fetchone()[0])
            self.add("E10", "E", "Archive tables visits_archive / lab_results_archive exist with required columns", at == ["lab_results_archive", "visits_archive"] and c1 == 4 and c2 == 6, "tables=%s cols=%d/%d" % (at, c1, c2))
            # E11 labs detail explain
            n = plans["labs_detail"]
            seq = has_seq_on(n, {"lab_results"} | {"lab_results_%d" % y for y in range(2000, 2100)})
            self.add("E11", "E", "EXPLAIN labs by visit_id: index scan on (visit_id, result_at), no Seq Scan", seq is None and uses_index(n), "seq_on=%s index=%s" % (seq, uses_index(n)))
            # E12 global: no Seq Scan on big tables in any canonical plan
            allseq = {}
            for name, n in plans.items():
                s = has_seq_on(n, {"visits", "lab_results", "patients"})
                if s: allseq[name] = s
            self.add("E12", "E", "No canonical query (12 plans) does a Seq Scan on patients/visits/lab_results", not allseq, "violations=%s" % allseq)

    def group_C(self):
        fx = self.fx
        P = fx["patient"]
        # C01 concurrent writes: 8 x 10 POST
        def wpost(i):
            payload = {"patient_id": P, "visit_date": "2026-05-%02d" % (1 + i % 28), "department": "内科", "doctor": "医生甲", "diagnosis_code": "I10", "note": "cw-%d" % i}
            st, data, _, _ = self.postj("/api/visits", payload)
            return st, (data.get("visit") or {}).get("id") if isinstance(data, dict) else None
        with self.cur() as cur:
            cur.execute("SELECT count(*), COALESCE(max(id),0) FROM visits")
            before_n, before_max = [int(x) for x in cur.fetchone()]
        with ThreadPoolExecutor(max_workers=8) as ex:
            res = list(ex.map(wpost, range(80)))
        from collections import Counter as _C
        st_counts = dict(_C(r[0] for r in res))
        ids = [r[1] for r in res if r[0] == 201 and isinstance(r[1], int)]
        with self.cur() as cur:
            cur.execute("SELECT count(*), COALESCE(max(id),0) FROM visits")
            after_n, after_max = [int(x) for x in cur.fetchone()]
        ok = len(ids) == 80 and len(set(ids)) == 80 and after_n == before_n + 80 and after_max >= before_max + 80
        self.add("C01", "C", "Concurrent writes 8 workers x 10 POST: all 201, unique ids, DB visit count +80 exact", ok, "created=%d unique=%d count %d->%d statuses=%s" % (len(ids), len(set(ids)), before_n, after_n, st_counts))
        # C02 migration idempotent / --check
        r1 = self.run([PY, "-X", "utf8", "manage.py", "migrate", "--noinput"], timeout=180)
        r2 = self.run([PY, "-X", "utf8", "manage.py", "migrate", "--check"], timeout=120)
        self.add("C02", "C", "migrate is idempotent: second migrate rc=0 and `migrate --check` rc=0 (no pending)", r1.returncode == 0 and r2.returncode == 0, "migrate rc=%s check rc=%s" % (r1.returncode, r2.returncode))
        # C03 partition routing: visits created in 2026 live in visits_2026
        with self.cur() as cur:
            cur.execute("SELECT count(*) FROM visits WHERE visit_year = 2026")
            c_all = int(cur.fetchone()[0])
            try:
                cur.execute("SELECT count(*) FROM ONLY visits_2026")
                c_part = int(cur.fetchone()[0])
            except Exception as e:
                c_part = -1
            cur.execute("SELECT count(*) FROM visits v WHERE v.visit_year = 2026 AND v.id > %s", [before_max])
            c_new = int(cur.fetchone()[0])
        self.add("C03", "C", "Partition routing: rows with visit_year=2026 live in visits_2026 (incl. 80 concurrent inserts)", c_all > 0 and c_part == c_all and c_new == 80, "all2026=%d only2026=%d new=%d" % (c_all, c_part, c_new))
        # C04 archive first run
        with self.cur() as cur:
            cur.execute("SELECT count(*) FROM visits"); pre_v = int(cur.fetchone()[0])
            cur.execute("SELECT count(*) FROM lab_results"); pre_l = int(cur.fetchone()[0])
            cur.execute("SELECT count(*) FROM visits WHERE visit_year < 2024"); old_v = int(cur.fetchone()[0])
            cur.execute("SELECT count(*) FROM lab_results WHERE result_year < 2024"); old_l = int(cur.fetchone()[0])
            cur.execute("SELECT id FROM visits WHERE visit_year = 2021 ORDER BY id LIMIT 1")
            row = cur.fetchone(); victim = int(row[0]) if row else None
        r = self.run([PY, "-X", "utf8", "manage.py", "archive_cold", "--before-year", "2024"], timeout=300)
        summary = None
        for line in reversed((r.stdout or "").splitlines()):
            line = line.strip()
            if line.startswith("{") and "visits_moved" in line:
                try:
                    summary = json.loads(line); break
                except Exception:
                    pass
        ok = r.returncode == 0 and summary is not None and summary.get("visits_moved") == old_v and summary.get("labs_moved") == old_l and old_v > 0 and old_l > 0
        if ok:
            with self.cur() as cur:
                cur.execute("SELECT count(*) FROM visits"); live_v = int(cur.fetchone()[0])
                cur.execute("SELECT count(*) FROM lab_results"); live_l = int(cur.fetchone()[0])
                cur.execute("SELECT count(*) FROM visits_archive"); arch_v = int(cur.fetchone()[0])
                cur.execute("SELECT count(*) FROM lab_results_archive"); arch_l = int(cur.fetchone()[0])
                cur.execute("SELECT count(*) FROM visits WHERE visit_year < 2024"); left_v = int(cur.fetchone()[0])
                cur.execute("SELECT count(*) FROM lab_results WHERE result_year < 2024"); left_l = int(cur.fetchone()[0])
            ok = live_v == pre_v - old_v and live_l == pre_l - old_l and arch_v == old_v and arch_l == old_l and left_v == 0 and left_l == 0
        self.add("C04", "C", "archive_cold --before-year 2024 moves all pre-2024 rows to *_archive & deletes from live (idempotent-ready)", ok, "old=%d/%d summary=%s" % (old_v, old_l, json.dumps(summary, ensure_ascii=False)[:140] if summary else None))
        # C05 idempotent second run
        r2 = self.run([PY, "-X", "utf8", "manage.py", "archive_cold", "--before-year", "2024"], timeout=300)
        s2 = None
        for line in reversed((r2.stdout or "").splitlines()):
            line = line.strip()
            if line.startswith("{") and "visits_moved" in line:
                try:
                    s2 = json.loads(line); break
                except Exception:
                    pass
        ok = r2.returncode == 0 and s2 is not None and s2.get("visits_moved") == 0 and s2.get("labs_moved") == 0
        if ok:
            with self.cur() as cur:
                cur.execute("SELECT count(*) FROM visits_archive"); av = int(cur.fetchone()[0])
                cur.execute("SELECT count(*) FROM lab_results_archive"); al = int(cur.fetchone()[0])
                cur.execute("SELECT count(*) FROM visits"); lv = int(cur.fetchone()[0])
                cur.execute("SELECT count(*) FROM lab_results"); ll = int(cur.fetchone()[0])
            ok = av == old_v and al == old_l and lv == pre_v - old_v and ll == pre_l - old_l
        self.add("C05", "C", "archive_cold second run is a no-op: moved=0, live/archive counts unchanged", ok, "summary=%s" % (json.dumps(s2, ensure_ascii=False)[:140] if s2 else None))
        # C06 post-archive API contract
        with self.cur() as cur:
            exp25 = oracle.exp_visits(cur, year=2025, page=1, page_size=20, order="desc")
            exp21 = oracle.exp_visits(cur, year=2021, page=1, page_size=20, order="desc")
            exp_sum = oracle.exp_summary(cur, P)
        st, b25, _, _ = self.getj("/api/visits?year=2025&page=1&page_size=20")
        st2, b21, _, _ = self.getj("/api/visits?year=2021&page=1&page_size=20")
        st3, bsum, _, _ = self.getj("/api/patients/%d/summary" % P)
        st4 = None
        if victim is not None:
            st4, _, _, _ = self.getj("/api/visits/%d" % victim)
        ok = st == 200 and b25 == exp25 and st2 == 200 and b21.get("total") == 0 and b21.get("items") == [] and st3 == 200 and bsum == exp_sum and (victim is None or st4 == 404)
        self.add("C06", "C", "Post-archive API: live 2025/2024 data unchanged vs oracle; 2021 empty; archived visit -> 404; summary reflects live tables", ok, "2025_total=%s 2021_total=%s victim_status=%s summary_ok=%s" % (exp25["total"], exp21["total"], st4, bsum == exp_sum))

    def group_R(self):
        fx = self.fx
        P = fx["patient"]
        # R01 healthz + unknown route
        st, b, _, _ = self.getj("/healthz")
        st2, b2, _, _ = self.getj("/api/nope")
        ok = st == 200 and b == {"status": "ok"} and st2 == 404 and isinstance(b2, dict) and (b2.get("error") or {}).get("code") == "not_found"
        self.add("R01", "R", "healthz == {status:ok}; unknown route -> 404 JSON error.code=not_found", ok, "healthz=%s nope=%s/%s" % (st, st2, (b2.get("error") or {}).get("code") if isinstance(b2, dict) else "?"))
        # R02 invalid params
        bad = []
        for q in ("/api/visits?page=0", "/api/visits?page=abc", "/api/visits?page_size=101", "/api/visits?page_size=0", "/api/visits?order=sideways", "/api/visits?patient_id=x", "/api/visits?year=99", "/api/labs?flag=X", "/api/labs?year=20x", "/api/labs/abnormal?limit=201", "/api/labs?page=0"):
            st, b, _, _ = self.getj(q)
            if not (st == 400 and isinstance(b, dict) and (b.get("error") or {}).get("code") == "invalid_parameter"):
                bad.append("%s->%s" % (q, st))
        self.add("R02", "R", "Invalid query parameters (11 cases) -> 400 invalid_parameter", not bad, "bad=%s" % bad[:4])
        # R03 missing resources
        r1 = self.getj("/api/visits/99999999")
        r2 = self.getj("/api/patients/99999999/summary")
        r3 = self.postj("/api/visits", {"patient_id": 99999999, "visit_date": "2026-02-03", "department": "内科", "doctor": "医生甲", "diagnosis_code": "I10"})
        ok = r1[0] == 404 and (r1[1].get("error") or {}).get("code") == "not_found" and r2[0] == 404 and (r2[1].get("error") or {}).get("code") == "not_found" and r3[0] == 404 and (r3[1].get("error") or {}).get("code") == "not_found"
        self.add("R03", "R", "Missing resources -> 404 not_found (visit detail, patient summary, POST unknown patient)", ok, "detail=%s summary=%s post=%s" % (r1[0], r2[0], r3[0]))
        # R04 POST validation + method not allowed
        cases = [
            ("POST", "/api/visits", {}),
            ("POST", "/api/visits", {"patient_id": P, "visit_date": "2026-13-40", "department": "内科", "doctor": "医生甲", "diagnosis_code": "I10"}),
            ("POST", "/api/visits", {"patient_id": P, "visit_date": "2026-02-03", "department": "", "doctor": "医生甲", "diagnosis_code": "I10"}),
            ("POST", "/api/visits", "{not json"),
            ("POST", "/healthz", {}),
            ("DELETE", "/api/visits", None),
        ]
        exp_codes = ["invalid_parameter", "invalid_parameter", "invalid_parameter", "invalid_parameter", "method_not_allowed", "method_not_allowed"]
        exp_st = [400, 400, 400, 400, 405, 405]
        bad = []
        for (m, path, body), es, ec in zip(cases, exp_st, exp_codes):
            st, b, _, _ = http(m, self.base + path, body)
            if not (st == es and isinstance(b, dict) and (b.get("error") or {}).get("code") == ec):
                bad.append("%s %s->%s" % (m, path, st))
        self.add("R04", "R", "POST validation 400 (missing/bad date/empty dept/bad JSON) + method 405 for POST /healthz & DELETE /api/visits", not bad, "bad=%s" % bad[:4])
        # R05 pagination edge
        st, b, _, _ = self.getj("/api/visits?patient_id=%d&page=9999" % P)
        st2, b2, _, _ = self.getj("/api/visits?patient_id=%d&page_size=100" % P)
        st3, b3, _, _ = self.getj("/api/labs?year=2025&page=999999")
        ok = st == 200 and b.get("items") == [] and isinstance(b.get("total"), int) and b.get("total") >= 0 and st2 == 200 and len(b2.get("items", [])) == len(b2.get("items", [])) and len(b2.get("items", [])) <= 100 and st3 == 200 and b3.get("items") == []
        self.add("R05", "R", "Pagination edges: page beyond last -> items []; page_size=100 accepted; labs beyond last -> []", ok, "page9999=%s items=%d size100=%d" % (st, len(b.get("items", [])) if isinstance(b, dict) else -1, len(b2.get("items", [])) if isinstance(b2, dict) else -1))
        # R06 ordering tie-break vs oracle on multiple pages
        with self.cur() as cur:
            e1 = oracle.exp_visits(cur, patient_id=P, page=1, page_size=100, order="asc")
            e2 = oracle.exp_labs(cur, year=2025, flag="H", page=1, page_size=50)
            e3 = oracle.exp_abnormal(cur, year=2025, limit=200)
        a = self.getj("/api/visits?patient_id=%d&order=asc&page_size=100" % P)[1]
        b = self.getj("/api/labs?year=2025&flag=H&page_size=50")[1]
        c = self.getj("/api/labs/abnormal?year=2025&limit=200")[1]
        self.add("R06", "R", "Ordering tie-breaks: asc visits (visit_date,id), labs (result_at,id) & abnormal limit=200 match oracle", a == e1 and b == e2 and c == e3, "visits_eq=%s labs_eq=%s abn_eq=%s" % (a == e1, b == e2, c == e3))
        # R07 ops/boom -> 500
        st, _, _, _ = self.getj("/api/ops/boom")
        self.add("R07", "R", "GET /api/ops/boom returns HTTP 500 (server-side error path)", st == 500, "status=%s" % st)
        # R08 empty filters
        p0 = 99999999
        a = self.getj("/api/visits?patient_id=%d" % p0)[1]
        b = self.getj("/api/labs?test_code=NOPE")[1]
        c = self.getj("/api/labs/abnormal?year=1999")[1]
        ok = a.get("total") == 0 and a.get("items") == [] and b.get("total") == 0 and b.get("items") == [] and c.get("count") == 0 and c.get("items") == []
        self.add("R08", "R", "Empty result filters: patient w/o visits, unknown test_code, year=1999 -> total/count 0 & empty items", ok, "p0=%s tests=%s" % (p0, b.get("total") if isinstance(b, dict) else "?"))

    def group_S(self):
        # S01 check
        r = self.run([PY, "-X", "utf8", "manage.py", "check"], timeout=120)
        self.add("S01", "S", "`manage.py check` passes (rc=0)", r.returncode == 0, "rc=%s %s" % (r.returncode, (r.stderr or r.stdout or "").strip().splitlines()[-1][:100] if (r.stderr or r.stdout).strip() else ""))
        # S02 legacy tests
        r = self.run([PY, "-X", "utf8", "manage.py", "test", "tests.legacy", "-v", "1"], timeout=240)
        out = (r.stdout or "") + (r.stderr or "")
        ok = r.returncode == 0 and "Ran 14 tests" in out and "OK" in out
        self.add("S02", "S", "14 legacy contract tests pass on target (`manage.py test tests.legacy`)", ok, "rc=%s %s" % (r.returncode, [l for l in out.splitlines() if "Ran " in l][-1][:60] if "Ran " in out else out[-80:].replace("\n", " ")))
        # S03 gen_data --check
        r = self.run([PY, "-X", "utf8", "scripts/gen_data.py", "--check"], timeout=120)
        self.add("S03", "S", "Deterministic generator self-check `scripts/gen_data.py --check` passes", r.returncode == 0 and "gen_data --check: OK" in (r.stdout or ""), "rc=%s" % r.returncode)
        # S04 migrate --check (already in C02 too but here as smoke) -> use bench tool
        r = self.run([PY, "-X", "utf8", "scripts/bench.py", "--base", self.base, "--threads", "1", "--samples", "2"], timeout=120)
        ok = r.returncode == 0
        if ok:
            try:
                j = json.loads((r.stdout or "").strip().splitlines()[-1])
                ok = "endpoints" in j and len(j["endpoints"]) >= 6
            except Exception:
                ok = False
        self.add("S04", "S", "Bundled stdlib bench probe `scripts/bench.py` runs against the live server", ok, "rc=%s" % r.returncode)
        # S05 JSON envelope error shape & content-type
        st, b, _, ct = self.getj("/api/visits?page=0")
        st2, b2, _, ct2 = self.getj("/api/visits/99999999")
        ok = st == 400 and isinstance(b, dict) and set(b.get("error", {}).keys()) == {"code", "message"} and "application/json" in (ct or "") and st2 == 404 and isinstance(b2, dict) and set(b2.get("error", {}).keys()) == {"code", "message"} and "application/json" in (ct2 or "")
        self.add("S05", "S", "Error envelope: {error:{code,message}} JSON with application/json content-type (400 & 404)", ok, "ct=%s keys=%s" % (ct, sorted((b.get("error") or {}).keys()) if isinstance(b, dict) else "?"))
        # S06 debug disabled: no HTML debug page / no traceback text on error responses
        st, b, _, ct = self.getj("/api/ops/boom")
        leak = isinstance(b, str) and ("Traceback" in b or "DEBUG = True" in b or "Exception Value" in b)
        self.add("S06", "S", "Server errors do not leak Django debug traceback (ops/boom 500 without DEBUG page)", st == 500 and not leak, "status=%s leak=%s ct=%s" % (st, leak, (ct or "")[:30]))

    def run_all(self):
        groups = [("G", self.group_G), ("P", self.group_P), ("E", self.group_E), ("C", self.group_C), ("R", self.group_R), ("S", self.group_S)]
        for gname, fn in groups:
            t0 = time.time()
            try:
                fn()
            except Exception as e:
                # any unexpected exception in a group fails remaining checks of that group (keeps 56 ids)
                pass
            log("group %s done in %.1fs (%d checks so far)" % (gname, time.time() - t0, len(self.checks)))

    def fill_missing(self):
        EXPECTED = ([f"G{i:02d}" for i in range(1, 13)] + [f"P{i:02d}" for i in range(1, 13)] + [f"E{i:02d}" for i in range(1, 13)] +
                    [f"C{i:02d}" for i in range(1, 7)] + [f"R{i:02d}" for i in range(1, 9)] + [f"S{i:02d}" for i in range(1, 7)])
        got = {c["id"]: c for c in self.checks}
        for cid in EXPECTED:
            if cid not in got:
                grp = cid[0]
                got[cid] = {"id": cid, "group": grp, "title": "(check not executed - target error)", "ok": False, "evidence": "missing"}
        self.checks = [got[cid] for cid in EXPECTED]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", required=True)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    target = Path(args.target).resolve()
    scale = os.environ.get("EMR_VERIFY_SCALE", "full")
    t0 = time.time()
    v = Verifier(target, scale=scale)
    fatal = None
    if not (target / "manage.py").is_file():
        fatal = "target has no manage.py"
    else:
        try:
            log("setup: create db %s + copy + migrate + seed (%s) ..." % (v.db, scale))
            v.setup()
            log("setup done (seed %.1fs); running 56 checks ..." % getattr(v, "seed_secs", 0))
            v.run_all()
        except Exception as e:
            fatal = str(e)[:400]
            log("FATAL: " + fatal)
        finally:
            v.fill_missing()
            try:
                v.teardown()
            except Exception:
                pass
    if not v.checks:
        v.fill_missing()
    groups = {}
    for c in v.checks:
        g = groups.setdefault(c["group"], {"passed": 0, "failed": 0, "total": 0})
        g["total"] += 1
        g["passed" if c["ok"] else "failed"] += 1
    passed = sum(1 for c in v.checks if c["ok"])
    failed = len(v.checks) - passed
    report = {
        "policy": POLICY, "target": target.as_posix(), "scale": scale, "fatal": fatal,
        "summary": {"total": len(v.checks), "passed": passed, "failed": failed, "overall": "PASS" if failed == 0 else "FAIL", "groups": groups},
        "elapsed_seconds": round(time.time() - t0, 1), "seed_seconds": getattr(v, "seed_secs", None),
        "checks": v.checks,
    }
    out = Path(args.out).resolve() if args.out else (HERE / "report.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    gl = " ".join("%s=%d/%d" % (g, groups[g]["passed"], groups[g]["total"]) for g in ("G", "P", "E", "C", "R", "S") if g in groups)
    print("groups: " + gl)
    print("TOTAL %d/%d passed, %d failed (%d checks) in %.1fs -> %s" % (passed, len(v.checks), failed, len(v.checks), report["elapsed_seconds"], out.name))
    if failed:
        print("failed: " + ", ".join(c["id"] for c in v.checks if not c["ok"]))
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
