#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Lightweight HTTP load probe (stdlib only): measures P50/P95/error-rate per endpoint.

Usage:
    python scripts/bench.py --base http://127.0.0.1:8000 --threads 8 --samples 20
Prints a JSON summary (per-endpoint p50_ms / p95_ms / errors), exit 0 always (informational).
"""
import argparse
import json
import threading
import time
import urllib.request


def one(url, timeout=10.0):
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            r.read()
            return (time.perf_counter() - t0) * 1000.0, r.status
    except Exception as e:
        return (time.perf_counter() - t0) * 1000.0, getattr(e, "code", 0)


def pct(vals, p):
    if not vals:
        return None
    s = sorted(vals)
    k = min(len(s) - 1, int(round((p / 100.0) * (len(s) - 1))))
    return round(s[k], 2)


def measure(url, samples, threads):
    out = []
    lock = threading.Lock()
    idx = [0]

    def worker():
        while True:
            with lock:
                if idx[0] >= samples:
                    return
                idx[0] += 1
            ms, status = one(url)
            with lock:
                out.append((ms, status))

    ts = [threading.Thread(target=worker) for _ in range(max(1, threads))]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    lat = [x[0] for x in out]
    errs = sum(1 for x in out if x[1] != 200)
    return {"p50_ms": pct(lat, 50), "p95_ms": pct(lat, 95), "max_ms": round(max(lat), 2) if lat else None, "errors": errs, "samples": len(out)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--samples", type=int, default=20)
    ap.add_argument("--ids", default="1,2,3")
    args = ap.parse_args()
    b = args.base.rstrip("/")
    first_id = int(args.ids.split(",")[0])
    endpoints = {
        "healthz": "/healthz",
        "visits_list": "/api/visits?patient_id=1&page=1&page_size=20",
        "visit_detail": "/api/visits/%d" % first_id,
        "labs_filter": "/api/labs?year=2025&test_code=HGB&page=1&page_size=20",
        "labs_abnormal": "/api/labs/abnormal?year=2025&limit=50",
        "patient_summary": "/api/patients/1/summary",
    }
    res = {}
    for name, path in endpoints.items():
        # warmup 2 (sequential) then concurrent samples
        for _ in range(2):
            one(b + path)
        res[name] = measure(b + path, args.samples, args.threads)
    print(json.dumps({"base": b, "threads": args.threads, "endpoints": res}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
