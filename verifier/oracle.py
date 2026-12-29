# -*- coding: utf-8 -*-
"""Independent Oracle for the EMR API (#17039).  Uses only SQL + the documented HTTP contract;
never imports target code.  Every expected list/order/number is computed with plain SQL."""
from __future__ import annotations

import datetime

BUDGETS = {
    "healthz": 50.0,
    "visits_list": 180.0,
    "visit_detail": 150.0,
    "labs_filter": 180.0,
    "labs_abnormal": 150.0,
    "patient_summary": 150.0,
    "visit_create": 150.0,
    "concurrent_p95": 400.0,
    "cold_first": 600.0,
    "visits_page100": 260.0,
    "abnormal_limit200": 220.0,
}

FLAGS = ("N", "H", "L")


def _visit_row(r):
    return {
        "id": int(r[0]), "patient_id": int(r[1]), "patient_name": r[2], "mrn": r[3],
        "visit_year": int(r[4]), "visit_date": r[5].isoformat() if hasattr(r[5], "isoformat") else str(r[5]),
        "department": r[6], "doctor": r[7], "diagnosis_code": r[8], "note": r[9],
    }


def _fmt_ts(v):
    if hasattr(v, "astimezone") and getattr(v, "tzinfo", None) is not None:
        v = v.astimezone(datetime.timezone.utc)
    return v.strftime("%Y-%m-%d %H:%M:%S") if hasattr(v, "strftime") else str(v)


def _lab_row(r):
    val = r[5]
    return {
        "id": int(r[0]), "visit_id": int(r[1]), "patient_id": int(r[2]), "result_year": int(r[3]),
        "test_code": r[4], "value_num": float(val), "unit": r[6], "flag": r[7],
        "result_at": _fmt_ts(r[8]),
    }


def exp_counts(cur):
    cur.execute("SELECT (SELECT count(*) FROM patients), (SELECT count(*) FROM visits), (SELECT count(*) FROM lab_results)")
    return tuple(int(x) for x in cur.fetchone())


def exp_visits(cur, patient_id=None, year=None, page=1, page_size=20, order="desc", include_note=True):
    where, args = [], []
    if patient_id is not None:
        where.append("v.patient_id = %s"); args.append(patient_id)
    if year is not None:
        where.append("v.visit_year = %s"); args.append(year)
    w = (" WHERE " + " AND ".join(where)) if where else ""
    cur.execute("SELECT count(*) FROM visits v" + w, args)
    total = int(cur.fetchone()[0])
    direction = "ASC" if order == "asc" else "DESC"
    sql = ("SELECT v.id, v.patient_id, p.name, p.mrn, v.visit_year, v.visit_date, v.department, v.doctor, v.diagnosis_code, v.note "
           "FROM visits v JOIN patients p ON p.id = v.patient_id" + w +
           " ORDER BY v.visit_date %s, v.id %s LIMIT %%s OFFSET %%s" % (direction, direction))
    cur.execute(sql, args + [page_size, (page - 1) * page_size])
    items = [_visit_row(r) for r in cur.fetchall()]
    if not include_note:
        for it in items:
            it.pop("note", None)
    return {"items": items, "page": page, "page_size": page_size, "total": total}


def exp_visit_detail(cur, vid):
    cur.execute("SELECT v.id, v.patient_id, p.name, p.mrn, v.visit_year, v.visit_date, v.department, v.doctor, v.diagnosis_code, v.note "
                "FROM visits v JOIN patients p ON p.id = v.patient_id WHERE v.id = %s", [vid])
    row = cur.fetchone()
    if row is None:
        return None
    cur.execute("SELECT id, visit_id, patient_id, result_year, test_code, value_num, unit, flag, result_at FROM lab_results "
                "WHERE visit_id = %s ORDER BY result_at DESC, id DESC", [vid])
    labs = [_lab_row(r) for r in cur.fetchall()]
    return {"visit": _visit_row(row), "labs": labs, "lab_count": len(labs)}


def exp_labs(cur, year=None, test_code=None, flag=None, page=1, page_size=20):
    where, args = [], []
    if year is not None:
        where.append("result_year = %s"); args.append(year)
    if test_code:
        where.append("test_code = %s"); args.append(test_code)
    if flag:
        where.append("flag = %s"); args.append(flag)
    w = (" WHERE " + " AND ".join(where)) if where else ""
    cur.execute("SELECT count(*) FROM lab_results" + w, args)
    total = int(cur.fetchone()[0])
    cur.execute("SELECT id, visit_id, patient_id, result_year, test_code, value_num, unit, flag, result_at FROM lab_results" + w +
                " ORDER BY result_at DESC, id DESC LIMIT %s OFFSET %s", args + [page_size, (page - 1) * page_size])
    return {"items": [_lab_row(r) for r in cur.fetchall()], "page": page, "page_size": page_size, "total": total}


def exp_abnormal(cur, year=None, limit=50):
    where, args = ["flag <> 'N'"], []
    if year is not None:
        where.append("result_year = %s"); args.append(year)
    cur.execute("SELECT id, visit_id, patient_id, result_year, test_code, value_num, unit, flag, result_at FROM lab_results WHERE " + " AND ".join(where) +
                " ORDER BY result_at DESC, id DESC LIMIT %s", args + [limit])
    items = [_lab_row(r) for r in cur.fetchall()]
    return {"items": items, "count": len(items)}


def exp_summary(cur, pid):
    cur.execute("SELECT id, mrn, name FROM patients WHERE id = %s", [pid])
    row = cur.fetchone()
    if row is None:
        return None
    cur.execute("SELECT count(*) FROM visits WHERE patient_id = %s", [pid])
    visit_count = int(cur.fetchone()[0])
    cur.execute("SELECT id, visit_date FROM visits WHERE patient_id = %s ORDER BY visit_date DESC, id DESC LIMIT 1", [pid])
    latest = cur.fetchone()
    cur.execute("SELECT visit_year, count(*) FROM visits WHERE patient_id = %s GROUP BY visit_year ORDER BY visit_year", [pid])
    by_year = {str(int(y)): int(c) for y, c in cur.fetchall()}
    cur.execute("SELECT count(*) FROM lab_results WHERE patient_id = %s", [pid])
    labs_count = int(cur.fetchone()[0])
    cur.execute("SELECT count(*) FROM lab_results WHERE patient_id = %s AND flag <> 'N'", [pid])
    abnormal = int(cur.fetchone()[0])
    return {
        "patient_id": int(row[0]), "mrn": row[1], "name": row[2], "visit_count": visit_count,
        "latest_visit_date": latest[1].isoformat() if latest else None,
        "latest_visit_id": int(latest[0]) if latest else None,
        "labs_count": labs_count, "abnormal_count": abnormal, "visits_by_year": by_year,
    }


def pick_fixtures(cur):
    """Deterministic fixture ids chosen from actual data (not hard-coded)."""
    fx = {}
    cur.execute("SELECT id, patient_id, visit_year FROM visits ORDER BY id LIMIT 1")
    fx["visit"] = cur.fetchone()
    cur.execute("SELECT patient_id FROM visits WHERE visit_year = 2025 GROUP BY patient_id HAVING count(*) >= 2 ORDER BY patient_id LIMIT 1")
    r = cur.fetchone(); fx["patient"] = int(r[0]) if r else fx["visit"][1]
    fx["patient_no_visits"] = None  # R08 uses a non-existent patient id (99999999 -> empty list, not 404)
    cur.execute("SELECT patient_id FROM lab_results WHERE flag <> 'N' AND result_year = 2025 GROUP BY patient_id ORDER BY count(*) DESC, patient_id LIMIT 1")
    r = cur.fetchone(); fx["patient_abnormal"] = int(r[0]) if r else fx["patient"]
    cur.execute("SELECT count(*) FROM visits WHERE visit_year < 2024")
    fx["old_visits"] = int(cur.fetchone()[0])
    cur.execute("SELECT count(*) FROM lab_results WHERE result_year < 2024")
    fx["old_labs"] = int(cur.fetchone()[0])
    cur.execute("SELECT count(*) FROM visits WHERE visit_year >= 2024")
    fx["new_visits"] = int(cur.fetchone()[0])
    cur.execute("SELECT count(*) FROM lab_results WHERE result_year >= 2024")
    fx["new_labs"] = int(cur.fetchone()[0])
    return fx


def exp_post_archive_summary(cur, pid):
    """Same as exp_summary but computed after archive (archive tables hold <2024 rows; live tables >=2024)."""
    return exp_summary(cur, pid)
