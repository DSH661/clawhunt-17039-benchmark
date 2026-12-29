"""EMR API 视图（initial 基线实现：故意保留朴素 ORM 写法——无索引、N+1、全表扫描、Python 端过滤）。"""
import datetime
import json

from django.db import connection
from django.http import JsonResponse

from .models import LabResult, Patient, Visit

FLAGS = ("N", "H", "L")


def _err(code, message, status=400):
    return JsonResponse({"error": {"code": code, "message": message}}, status=status)


def _parse_int(raw, name, default=None, minv=None, maxv=None):
    if raw is None or raw == "":
        return default
    try:
        v = int(raw)
    except (TypeError, ValueError):
        raise ValueError(name)
    if minv is not None and v < minv:
        raise ValueError(name)
    if maxv is not None and v > maxv:
        raise ValueError(name)
    return v


def _visit_item(v):
    p = Patient.objects.get(pk=v.patient_id)          # baseline: N+1 query per row
    return {
        "id": v.id, "patient_id": v.patient_id, "patient_name": p.name, "mrn": p.mrn,
        "visit_year": v.visit_year, "visit_date": v.visit_date.isoformat(),
        "department": v.department, "doctor": v.doctor, "diagnosis_code": v.diagnosis_code, "note": v.note,
    }


def _lab_item(l):
    return {
        "id": l.id, "visit_id": l.visit_id, "patient_id": l.patient_id, "result_year": l.result_year,
        "test_code": l.test_code, "value_num": float(l.value_num), "unit": l.unit, "flag": l.flag,
        "result_at": l.result_at.strftime("%Y-%m-%d %H:%M:%S"),
    }


def healthz(request):
    if request.method != "GET":
        return _err("method_not_allowed", "GET only", 405)
    return JsonResponse({"status": "ok"})


def ops_boom(request):
    raise RuntimeError("intentional boom for error-contract tests")


def visits_collection(request):
    if request.method == "GET":
        try:
            patient_id = _parse_int(request.GET.get("patient_id"), "patient_id", None, 1)
            year = _parse_int(request.GET.get("year"), "year", None, 1900, 2200)
            page = _parse_int(request.GET.get("page"), "page", 1, 1)
            page_size = _parse_int(request.GET.get("page_size"), "page_size", 20, 1, 100)
            order = request.GET.get("order", "desc")
            if order not in ("asc", "desc"):
                raise ValueError("order")
        except ValueError as e:
            return _err("invalid_parameter", str(e))
        qs = Visit.objects.all()
        if patient_id is not None:
            qs = qs.filter(patient_id=patient_id)
        if year is not None:
            qs = qs.filter(visit_year=year)
        qs = qs.order_by("visit_date", "id") if order == "asc" else qs.order_by("-visit_date", "-id")
        total = qs.count()
        rows = list(qs[(page - 1) * page_size: page * page_size])
        return JsonResponse({"items": [_visit_item(v) for v in rows], "page": page, "page_size": page_size, "total": total})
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
            diagnosis_code = str(body.get("diagnosis_code") or "")
            note = str(body.get("note") or "")
        except Exception:
            return _err("invalid_parameter", "fields")
        if not department or len(department) > 48 or not doctor or len(doctor) > 64 or not diagnosis_code or len(diagnosis_code) > 24 or len(note) > 500:
            return _err("invalid_parameter", "fields")
        patient = Patient.objects.filter(pk=patient_id).first()
        if patient is None:
            return _err("not_found", "patient not found", 404)
        v = Visit.objects.create(patient_id=patient_id, visit_year=visit_date.year, visit_date=visit_date,
                                 department=department, doctor=doctor, diagnosis_code=diagnosis_code, note=note)
        return JsonResponse({"visit": _visit_item(v)}, status=201)
    return _err("method_not_allowed", "GET or POST only", 405)


def visit_detail(request, vid):
    if request.method != "GET":
        return _err("method_not_allowed", "GET only", 405)
    try:
        vid_i = int(vid)
    except ValueError:
        return _err("invalid_parameter", "id")
    v = Visit.objects.filter(pk=vid_i).first()
    if v is None:
        return _err("not_found", "visit not found", 404)
    # baseline: load ALL labs of the patient, then filter this visit in Python
    all_labs = list(LabResult.objects.filter(patient_id=v.patient_id).order_by("-result_at", "-id"))
    labs = [l for l in all_labs if l.visit_id == v.id]
    return JsonResponse({"visit": _visit_item(v), "labs": [_lab_item(l) for l in labs], "lab_count": len(labs)})


def labs_collection(request):
    if request.method != "GET":
        return _err("method_not_allowed", "GET only", 405)
    try:
        year = _parse_int(request.GET.get("year"), "year", None, 1900, 2200)
        page = _parse_int(request.GET.get("page"), "page", 1, 1)
        page_size = _parse_int(request.GET.get("page_size"), "page_size", 20, 1, 100)
    except ValueError as e:
        return _err("invalid_parameter", str(e))
    test_code = request.GET.get("test_code")
    flag = request.GET.get("flag")
    if flag is not None and flag not in FLAGS:
        return _err("invalid_parameter", "flag")
    qs = LabResult.objects.all()
    if year is not None:
        qs = qs.filter(result_year=year)
    if test_code:
        qs = qs.filter(test_code=test_code)
    if flag:
        qs = qs.filter(flag=flag)
    qs = qs.order_by("-result_at", "-id")
    total = qs.count()
    rows = list(qs[(page - 1) * page_size: page * page_size])
    return JsonResponse({"items": [_lab_item(l) for l in rows], "page": page, "page_size": page_size, "total": total})


def labs_abnormal(request):
    if request.method != "GET":
        return _err("method_not_allowed", "GET only", 405)
    try:
        year = _parse_int(request.GET.get("year"), "year", None, 1900, 2200)
        limit = _parse_int(request.GET.get("limit"), "limit", 50, 1, 200)
    except ValueError as e:
        return _err("invalid_parameter", str(e))
    qs = LabResult.objects.exclude(flag="N")
    if year is not None:
        qs = qs.filter(result_year=year)
    rows = list(qs.order_by("-result_at", "-id")[:limit])
    return JsonResponse({"items": [_lab_item(l) for l in rows], "count": len(rows)})


def patient_summary(request, pid):
    if request.method != "GET":
        return _err("method_not_allowed", "GET only", 405)
    try:
        pid_i = int(pid)
    except ValueError:
        return _err("invalid_parameter", "id")
    p = Patient.objects.filter(pk=pid_i).first()
    if p is None:
        return _err("not_found", "patient not found", 404)
    visits = list(Visit.objects.filter(patient_id=pid_i).order_by("visit_date", "id"))
    by_year = {}
    latest = None
    for v in visits:
        by_year[str(v.visit_year)] = by_year.get(str(v.visit_year), 0) + 1
        if latest is None or (v.visit_date, v.id) > (latest.visit_date, latest.id):
            latest = v
    labs_count = 0
    abnormal = 0
    for v in visits:                                   # baseline: one scan of lab_results per visit (no index)
        for l in LabResult.objects.filter(visit_id=v.id):
            labs_count += 1
            if l.flag != "N":
                abnormal += 1
    return JsonResponse({
        "patient_id": p.id, "mrn": p.mrn, "name": p.name, "visit_count": len(visits),
        "latest_visit_date": latest.visit_date.isoformat() if latest else None,
        "latest_visit_id": latest.id if latest else None,
        "labs_count": labs_count, "abnormal_count": abnormal, "visits_by_year": by_year,
    })


def not_found_route(request, *args, **kwargs):
    return _err("not_found", "route not found", 404)
