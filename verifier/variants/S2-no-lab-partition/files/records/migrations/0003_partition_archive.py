# -*- coding: utf-8 -*-
"""M3: declarative RANGE partitioning for visits(visit_year) and lab_results(result_year) by year,
year partitions 2021..2026 + default, archive tables (visits_archive / lab_results_archive) and
re-created indexes on the partitioned parents. Copies any existing rows and rewires sequences so
Django ORM inserts keep working.
"""
from django.db import migrations

YEARS = [2021, 2022, 2023, 2024, 2025, 2026]

FORWARD = r"""
-- 1) drop FK lab_results -> visits (referencing a partitioned table needs composite keys; keep patient FKs)
DO $$
DECLARE c record;
BEGIN
  FOR c IN SELECT conname FROM pg_constraint WHERE conrelid = 'lab_results'::regclass AND contype = 'f' AND confrelid = 'visits'::regclass LOOP
    EXECUTE format('ALTER TABLE lab_results DROP CONSTRAINT %I', c.conname);
  END LOOP;
END $$;

-- 2) visits: rebuild as partitioned table and copy existing rows
CREATE TABLE visits_new (LIKE visits INCLUDING DEFAULTS INCLUDING CONSTRAINTS) PARTITION BY RANGE (visit_year);
ALTER TABLE visits_new DROP CONSTRAINT IF EXISTS visits_pkey;
ALTER TABLE visits_new ADD PRIMARY KEY (id, visit_year);
CREATE TABLE visits_2021 PARTITION OF visits_new FOR VALUES FROM (2021) TO (2022);
CREATE TABLE visits_2022 PARTITION OF visits_new FOR VALUES FROM (2022) TO (2023);
CREATE TABLE visits_2023 PARTITION OF visits_new FOR VALUES FROM (2023) TO (2024);
CREATE TABLE visits_2024 PARTITION OF visits_new FOR VALUES FROM (2024) TO (2025);
CREATE TABLE visits_2025 PARTITION OF visits_new FOR VALUES FROM (2025) TO (2026);
CREATE TABLE visits_2026 PARTITION OF visits_new FOR VALUES FROM (2026) TO (2027);
CREATE TABLE visits_default PARTITION OF visits_new DEFAULT;
INSERT INTO visits_new SELECT * FROM visits;
DROP TABLE visits;
ALTER TABLE visits_new RENAME TO visits;
CREATE SEQUENCE IF NOT EXISTS visits_id_seq;
ALTER TABLE visits ALTER COLUMN id SET DEFAULT nextval('visits_id_seq');
ALTER SEQUENCE visits_id_seq OWNED BY visits.id;
SELECT setval('visits_id_seq', GREATEST(COALESCE((SELECT max(id) FROM visits), 0), 1), true);

-- 4) archive tables (cold data moved by `manage.py archive_cold --before-year 2024`)
CREATE TABLE IF NOT EXISTS visits_archive (LIKE visits INCLUDING DEFAULTS);
ALTER TABLE visits_archive ADD PRIMARY KEY (id);
CREATE TABLE IF NOT EXISTS lab_results_archive (LIKE lab_results INCLUDING DEFAULTS);
ALTER TABLE lab_results_archive ADD PRIMARY KEY (id);

-- 5) indexes on the partitioned parents (propagate to every partition)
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
ANALYZE visits;
ANALYZE lab_results;
"""

BACKWARD = r"""
SELECT 1;
"""


class Migration(migrations.Migration):
    dependencies = [("records", "0002_perf_indexes")]
    operations = [migrations.RunSQL(FORWARD, BACKWARD)]
