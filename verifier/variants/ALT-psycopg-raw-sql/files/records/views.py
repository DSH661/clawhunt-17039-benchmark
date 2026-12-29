"""ALT second correct implementation: pure psycopg raw-SQL view layer (no Django ORM for reads).
Same HTTP contract and same schema/migrations as the reference; different query/structure style:
explicit connections, hand-written SQL, dict rows, manual pagination and aggregate queries."""
import datetime
import json

from django.db import connection as dj_connection
from django.http import JsonResponse

FLAGS = ("N", "H", "L")
VISIT_SELECT = ("SELECT v.id, v.patient_id, p.name AS patient_name, p.mrn, v.visit_year, v.visit_date, "
                "v.department, v.doctor, v.diagnosis_code, v.note FROM visits v JOIN patients p ON p.id = v.patient_id")
LAB_COLS = "id, visit_id, patient_id, result_year, test_code, value_num, unit, flag, result_at"
COLS = ["id", "patient_id", "patient_name", "mrn", "visit_year", "visit_date", "department", "doctor", "diagnosis_code", "note"]
LCOLS = ["id", "visit_id", "patient_id", "result_year", "test_code", "value_num", "unit", "flag", "result_at"]


def _err(code, message, status=400):
    return JsonResponse({"error": {"code": code, "message": message}}, status=status)


def _num(raw, name, default=None, lo=None, hi=None):
    if raw is None or raw == "":
        return default
    try:
        v = int(raw)
    except (TypeError, ValueError):
        raise ValueError(name)
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        raise ValueError(name)
    return v


def _visit(row):
    d = dict(zip(COLS, row))
    d["visit_date"] = d["visit_date"].isoformat()
    return d


def _lab(row):
    d = dict(zip(LCOLS, row))
    d["value_num"] = float(d["value_num"])
    v = d["result_at"]
    if getattr(v, "tzinfo", None) is not None:
        v = v.astimezone(datetime.timezone.utc)
    d["result_at"] = v.strftime("%Y-%m-%d %H:%M:%S")
    return d


def healthz(request):
    if request.method != "GET":
        return _err("method_not_allowed", "GET only", 405)
    return JsonResponse({"status": "ok"})


def ops_boom(request):
    raise RuntimeError("intentional boom for error-contract tests")


def visits_collection(request):
    if request.method == "GET":
        try:
            patient_id = _num(request.GET.get("patient_id"), "patient_id", None, 1)
            year = _num(request.GET.get("year"), "year", None, 1900, 2200)
            page = _num(request.GET.get("page"), "page", 1, 1)
            page_size = _num(request.GET.get("page_size"), "page_size", 20, 1, 100)
            order = request.GET.get("order", "desc")
            if order not in ("asc", "desc"):
                raise ValueError("order")
        except ValueError as e:
            return _err("invalid_parameter", str(e))
        where, args = [], []
        if patient_id is not None:
            where.append("v.patient_id = %s"); args.append(patient_id)
        if year is not None:
            where.append("v.visit_year = %s"); args.append(year)
        w = (" WHERE " + " AND ".join(where)) if where else ""
        direction = "ASC" if order == "asc" else "DESC"
        with dj_connection.cursor() as cur:
            cur.execute("SELECT count(*) FROM visits v" + w, args)
            total = int(cur.fetchone()[0])
            cur.execute(VISIT_SELECT + w + " ORDER BY v.visit_date %s, v.id %s LIMIT %%s OFFSET %%s" % (direction, direction),
                        args + [page_size, (page - 1) * page_size])
            items = [_visit(r) for r in cur.fetchall()]
        return JsonResponse({"items": items, "page": page, "page_size": page_size, "total": total})
    if request.method == "POST":
        try:
            body = json.loads(request.body.decode("utf-8") or "{}")
        except Exception:
            return _err("invalid_parameter", "body")
        if not isinstance(body, dict):
            return _err("invalid_parameter", "body")
        try:
            patient_id = int(body.get("patient_id"))
            visit_date = datetime.date.fromisoformat(str(body.get("visit_date")))
            department = str(body.get("department") or "")
            doctor = str(body.get("doctor") or "")
            diagnosis = str(body.get("diagnosis_code") or "")
            note = str(body.get("note") or "")
        except Exception:
            return _err("invalid_parameter", "fields")
        if not department or len(department) > 48 or not doctor or len(doctor) > 64 or not diagnosis or len(diagnosis) > 24 or len(note) > 500:
            return _err("invalid_parameter", "fields")
        with dj_connection.cursor() as cur:
            cur.execute("SELECT id, name, mrn FROM patients WHERE id = %s", [patient_id])
            pr = cur.fetchone()
            if pr is None:
                return _err("not_found", "patient not found", 404)
            cur.execute("INSERT INTO visits (patient_id, visit_year, visit_date, department, doctor, diagnosis_code, note, created_at) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s, now() AT TIME ZONE 'UTC') RETURNING id",
                        [patient_id, visit_date.year, visit_date, department, doctor, diagnosis, note])
            vid = int(cur.fetchone()[0])
        return JsonResponse({"visit": {"id": vid, "patient_id": patient_id, "patient_name": pr[1], "mrn": pr[2], "visit_year": visit_date.year,
                                       "visit_date": visit_date.isoformat(), "department": department, "doctor": doctor,
                                       "diagnosis_code": diagnosis, "note": note}}, status=201)
    return _err("method_not_allowed", "GET or POST only", 405)


def visit_detail(request, vid):
    if request.method != "GET":
        return _err("method_not_allowed", "GET only", 405)
    try:
        vid_i = int(vid)
    except ValueError:
        return _err("invalid_parameter", "id")
    with dj_connection.cursor() as cur:
        cur.execute(VISIT_SELECT + " WHERE v.id = %s", [vid_i])
        row = cur.fetchone()
        if row is None:
            return _err("not_found", "visit not found", 404)
        cur.execute("SELECT " + LAB_COLS + " FROM lab_results WHERE visit_id = %s ORDER BY result_at DESC, id DESC", [vid_i])
        labs = [_lab(r) for r in cur.fetchall()]
    return JsonResponse({"visit": _visit(row), "labs": labs, "lab_count": len(labs)})


def labs_collection(request):
    if request.method != "GET":
        return _err("method_not_allowed", "GET only", 405)
    try:
        year = _num(request.GET.get("year"), "year", None, 1900, 2200)
        page = _num(request.GET.get("page"), "page", 1, 1)
        page_size = _num(request.GET.get("page_size"), "page_size", 20, 1, 100)
    except ValueError as e:
        return _err("invalid_parameter", str(e))
    test_code = request.GET.get("test_code")
    flag = request.GET.get("flag")
    if flag is not None and flag not in FLAGS:
        return _err("invalid_parameter", "flag")
    where, args = [], []
    if year is not None:
        where.append("result_year = %s"); args.append(year)
    if test_code:
        where.append("test_code = %s"); args.append(test_code)
    if flag:
        where.append("flag = %s"); args.append(flag)
    w = (" WHERE " + " AND ".join(where)) if where else ""
    with dj_connection.cursor() as cur:
        cur.execute("SELECT count(*) FROM lab_results" + w, args)
        total = int(cur.fetchone()[0])
        cur.execute("SELECT " + LAB_COLS + " FROM lab_results" + w + " ORDER BY result_at DESC, id DESC LIMIT %s OFFSET %s",
                    args + [page_size, (page - 1) * page_size])
        items = [_lab(r) for r in cur.fetchall()]
    return JsonResponse({"items": items, "page": page, "page_size": page_size, "total": total})


def labs_abnormal(request):
    if request.method != "GET":
        return _err("method_not_allowed", "GET only", 405)
    try:
        year = _num(request.GET.get("year"), "year", None, 1900, 2200)
        limit = _num(request.GET.get("limit"), "limit", 50, 1, 200)
    except ValueError as e:
        return _err("invalid_parameter", str(e))
    where, args = ["flag <> 'N'"], []
    if year is not None:
        where.append("result_year = %s"); args.append(year)
    with dj_connection.cursor() as cur:
        cur.execute("SELECT " + LAB_COLS + " FROM lab_results WHERE " + " AND ".join(where) + " ORDER BY result_at DESC, id DESC LIMIT %s",
                    args + [limit])
        items = [_lab(r) for r in cur.fetchall()]
    return JsonResponse({"items": items, "count": len(items)})


def patient_summary(request, pid):
    if request.method != "GET":
        return _err("method_not_allowed", "GET only", 405)
    try:
        pid_i = int(pid)
    except ValueError:
        return _err("invalid_parameter", "id")
    with dj_connection.cursor() as cur:
        cur.execute("SELECT id, mrn, name FROM patients WHERE id = %s", [pid_i])
        p = cur.fetchone()
        if p is None:
            return _err("not_found", "patient not found", 404)
        cur.execute("SELECT v.visit_year, count(*) FROM visits v WHERE v.patient_id = %s GROUP BY v.visit_year ORDER BY v.visit_year", [pid_i])
        by_year = {str(int(y)): int(c) for y, c in cur.fetchall()}
        cur.execute("SELECT count(*) FROM visits v WHERE v.patient_id = %s", [pid_i])
        vc = int(cur.fetchone()[0])
        cur.execute("SELECT id, visit_date FROM visits v WHERE v.patient_id = %s ORDER BY v.visit_date DESC, v.id DESC LIMIT 1", [pid_i])
        latest = cur.fetchone()
        cur.execute("SELECT count(*) FILTER (WHERE flag = 'N'), count(*) FILTER (WHERE flag <> 'N'), count(*) FROM lab_results l WHERE l.patient_id = %s", [pid_i])
        _n, abnormal, labs_count = [int(x or 0) for x in cur.fetchone()]
    return JsonResponse({
        "patient_id": int(p[0]), "mrn": p[1], "name": p[2], "visit_count": vc,
        "latest_visit_date": latest[1].isoformat() if latest else None,
        "latest_visit_id": int(latest[0]) if latest else None,
        "labs_count": labs_count, "abnormal_count": abnormal, "visits_by_year": by_year,
    })


def not_found_route(request, *args, **kwargs):
    return _err("not_found", "route not found", 404)
