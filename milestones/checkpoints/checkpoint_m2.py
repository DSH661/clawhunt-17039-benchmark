# -*- coding: utf-8 -*-
"""M2 checkpoint: indexes migration (>=10 CREATE INDEX, composite + partial) and rewritten views (no N+1)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import _lib

def main():
    m2 = _lib.read("solution/reference/records/migrations/0002_perf_indexes.py")
    v = _lib.read("solution/reference/records/views.py")
    idx_ok = m2.count("CREATE INDEX") >= 10 and "ix_visits_patient_date" in m2 and "ix_labs_year_test_result" in m2 and "WHERE flag <> 'N'" in m2
    view_ok = 'select_related("patient")' in v and "LabResult.objects.filter(visit_id=v.id)" in v and "Patient.objects.get(pk=v.patient_id)" not in v and "all_labs" not in v
    _lib.finish("M2", "indexes + query rewrite", idx_ok and view_ok, {"index_patterns": idx_ok, "views_rewritten": view_ok})

if __name__ == "__main__":
    main()
