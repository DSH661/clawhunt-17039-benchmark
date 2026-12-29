# -*- coding: utf-8 -*-
import hashlib, json, os, subprocess, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PKG = HERE.parents[1]
PY = sys.executable


def read(rel):
    p = PKG / rel
    return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""


def env_with_db():
    e = dict(os.environ)
    e.setdefault("PYTHONUTF8", "1")
    e.setdefault("EMR_DB_HOST", "127.0.0.1")
    e.setdefault("EMR_DB_PORT", "54329")
    e.setdefault("EMR_DB_USER", "postgres")
    e.setdefault("EMR_DB_PASSWORD", "")
    e.setdefault("EMR_SECRET_KEY", "checkpoint-only-secret")
    e.setdefault("EMR_DEBUG", "0")
    e.setdefault("EMR_DB_NAME", "emr_ckpt_%d" % os.getpid())
    return e


def run(cmd, cwd=None, timeout=300, env=None):
    return subprocess.run(cmd, cwd=str(cwd or PKG), env=env or env_with_db(), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)


def finish(cid, name, ok, details):
    print(json.dumps({"id": cid, "name": name, "ok": bool(ok), "details": details}, ensure_ascii=False))
    print(("[%s] %s" % (cid, "PASS" if ok else "FAIL")))
    sys.exit(0 if ok else 1)
