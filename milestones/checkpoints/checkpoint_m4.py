# -*- coding: utf-8 -*-
"""M4 checkpoint: connection/timeout boundaries, capacity plan, and verifier SLO budgets configured."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _lib

def main():
    st = _lib.read("solution/reference/emr_site/settings.py")
    cap = _lib.read("task/docs/CAPACITY.md")
    orc = _lib.read("verifier/oracle.py")
    conn_ok = "statement_timeout=5000" in st and "application_name=emr_api" in st and '"CONN_MAX_AGE": 0' in st
    cap_ok = all(k in cap for k in ("autovacuum", "PgBouncer", "archive_cold", "分区"))
    budgets_ok = all(k in orc for k in ("180.0", "150.0", "400.0", "50.0"))
    _lib.finish("M4", "connection/capacity", conn_ok and cap_ok and budgets_ok, {"settings": conn_ok, "capacity_doc": cap_ok, "budgets": budgets_ok})

if __name__ == "__main__":
    main()
