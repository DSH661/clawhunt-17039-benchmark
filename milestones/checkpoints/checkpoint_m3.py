# -*- coding: utf-8 -*-
"""M3 checkpoint: declarative yearly partitioning (both tables, 2021..2026+default), archive tables, archive_cold command."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _lib

def main():
    m3 = _lib.read("solution/reference/records/migrations/0003_partition_archive.py")
    a = _lib.read("solution/reference/records/management/commands/archive_cold.py")
    parts = all(k in m3 for k in ("PARTITION BY RANGE (visit_year)", "PARTITION BY RANGE (result_year)", "visits_2021", "visits_2026", "visits_default", "lab_results_2026", "lab_results_default"))
    arch_tables = "visits_archive" in m3 and "lab_results_archive" in m3 and "OWNED BY visits.id" in m3 and "OWNED BY lab_results.id" in m3
    cmd_ok = "INSERT INTO visits_archive" in a and "DELETE FROM visits" in a and "INSERT INTO lab_results_archive" in a and "DELETE FROM lab_results" in a and "ON CONFLICT (id) DO NOTHING" in a and "transaction.atomic" in a
    _lib.finish("M3", "partition + archive", parts and arch_tables and cmd_ok, {"partition_sql": parts, "archive_tables_and_sequences": arch_tables, "archive_cold": cmd_ok})

if __name__ == "__main__":
    main()
