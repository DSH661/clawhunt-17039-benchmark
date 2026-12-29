# -*- coding: utf-8 -*-
"""M3: archive cold visits/lab_results older than --before-year into *_archive tables (idempotent).

Usage: python manage.py archive_cold --before-year 2024
Moves visits with visit_year < Y and lab_results with result_year < Y in one transaction and prints a JSON summary.
"""
import json

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction


class Command(BaseCommand):
    help = "Archive cold EMR data older than --before-year into visits_archive / lab_results_archive"

    def add_arguments(self, parser):
        parser.add_argument("--before-year", type=int, default=2024)

    def handle(self, *args, **opts):
        y = int(opts["before_year"])
        if y < 2000 or y > 2100:
            raise CommandError("before-year out of range")
        with transaction.atomic(), connection.cursor() as cur:
            cur.execute("SELECT count(*) FROM visits WHERE visit_year < %s", [y])
            visits_before = cur.fetchone()[0]
            cur.execute("SELECT count(*) FROM lab_results WHERE result_year < %s", [y])
            labs_before = cur.fetchone()[0]
            cur.execute("INSERT INTO visits_archive SELECT * FROM visits WHERE visit_year < %s ON CONFLICT (id) DO NOTHING", [y])
            visits_inserted = cur.rowcount
            cur.execute("DELETE FROM visits WHERE visit_year < %s", [y])
            visits_deleted = cur.rowcount
            cur.execute("INSERT INTO lab_results_archive SELECT * FROM lab_results WHERE result_year < %s ON CONFLICT (id) DO NOTHING", [y])
            labs_inserted = cur.rowcount
            cur.execute("DELETE FROM lab_results WHERE result_year < %s", [y])
            labs_deleted = cur.rowcount
            cur.execute("SELECT count(*) FROM visits")
            visits_live = cur.fetchone()[0]
            cur.execute("SELECT count(*) FROM lab_results")
            labs_live = cur.fetchone()[0]
            cur.execute("SELECT count(*) FROM visits_archive")
            visits_arch = cur.fetchone()[0]
            cur.execute("SELECT count(*) FROM lab_results_archive")
            labs_arch = cur.fetchone()[0]
        print(json.dumps({"before_year": y, "visits_moved": int(visits_inserted), "labs_moved": int(labs_inserted),
                          "visits_deleted": int(visits_deleted), "labs_deleted": int(labs_deleted),
                          "visits_live": int(visits_live), "labs_live": int(labs_live),
                          "visits_archive": int(visits_arch), "labs_archive": int(labs_arch)}, ensure_ascii=False))
