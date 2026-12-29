# -*- coding: utf-8 -*-
"""M1 checkpoint: initial workspace runs (check + 14 legacy contract tests) and baseline docs exist."""
import sys, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _lib

def main():
    t = _lib.read("task/TASK.md"); b = _lib.read("task/docs/BASELINE.md"); c = _lib.read("task/docs/CAPACITY.md")
    docs_ok = len(t) > 3000 and "275" in b and "2183" in b and "autovacuum" in c
    env = _lib.env_with_db()
    chk = _lib.run([_lib.PY, "-X", "utf8", "manage.py", "check"], cwd=_lib.PKG / "task" / "initial", env=env, timeout=120)
    tst = _lib.run([_lib.PY, "-X", "utf8", "manage.py", "test", "tests.legacy", "-v", "1"], cwd=_lib.PKG / "task" / "initial", env=env, timeout=240)
    out = (tst.stdout or "") + (tst.stderr or "")
    tests_ok = tst.returncode == 0 and "Ran 14 tests" in out and "OK" in out
    _lib.finish("M1", "baseline reproduction", docs_ok and chk.returncode == 0 and tests_ok,
                {"docs": docs_ok, "manage_check_rc": chk.returncode, "legacy_tests_rc": tst.returncode, "legacy": [l for l in out.splitlines() if "Ran " in l][-1:]})

if __name__ == "__main__":
    main()
