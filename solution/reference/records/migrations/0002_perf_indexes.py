# -*- coding: utf-8 -*-
"""M2: composite / covering / partial indexes for the hot EMR query paths (baseline has none)."""
from django.db import migrations

FORWARD = r"""
CREATE INDEX IF NOT EXISTS ix_visits_patient_date ON visits (patient_id, visit_date DESC, id DESC);
CREATE INDEX IF NOT EXISTS ix_visits_patient_year ON visits (patient_id, visit_year, visit_date);
CREATE INDEX IF NOT EXISTS ix_visits_year_date ON visits (visit_year, visit_date DESC, id DESC);
CREATE INDEX IF NOT EXISTS ix_visits_date_id ON visits (visit_date DESC, id DESC);
CREATE INDEX IF NOT EXISTS ix_labs_visit_result ON lab_results (visit_id, result_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS ix_labs_year_test_result ON lab_results (result_year, test_code, result_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS ix_labs_year_result ON lab_results (result_year, result_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS ix_labs_year_flag_result ON lab_results (result_year, flag, result_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS ix_labs_patient ON lab_results (patient_id);
CREATE INDEX IF NOT EXISTS ix_labs_abnormal_patient ON lab_results (patient_id) WHERE flag <> 'N';
CREATE INDEX IF NOT EXISTS ix_labs_abnormal_any ON lab_results (result_at DESC, id DESC) WHERE flag <> 'N';
CREATE INDEX IF NOT EXISTS ix_labs_abnormal_year ON lab_results (result_year, result_at DESC, id DESC) WHERE flag <> 'N';
"""

BACKWARD = r"""
DROP INDEX IF EXISTS ix_labs_abnormal_year;
DROP INDEX IF EXISTS ix_labs_abnormal_any;
DROP INDEX IF EXISTS ix_labs_abnormal_patient;
DROP INDEX IF EXISTS ix_labs_patient;
DROP INDEX IF EXISTS ix_labs_year_flag_result;
DROP INDEX IF EXISTS ix_labs_year_result;
DROP INDEX IF EXISTS ix_labs_year_test_result;
DROP INDEX IF EXISTS ix_labs_visit_result;
DROP INDEX IF EXISTS ix_visits_date_id;
DROP INDEX IF EXISTS ix_visits_year_date;
DROP INDEX IF EXISTS ix_visits_patient_year;
DROP INDEX IF EXISTS ix_visits_patient_date;
"""


class Migration(migrations.Migration):
    dependencies = [("records", "0001_initial")]
    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
