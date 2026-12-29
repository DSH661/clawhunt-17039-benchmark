# -*- coding: utf-8 -*-
"""14 legacy functional contract tests for the EMR API (must pass on initial baseline AND reference)."""
import datetime
import json

from django.test import Client, TestCase

from records.models import LabResult, Patient, Visit


class EmrContractTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.p1 = Patient.objects.create(mrn="MRN90000001", name="测试甲", gender="M", birth_year=1970)
        cls.p2 = Patient.objects.create(mrn="MRN90000002", name="测试乙", gender="F", birth_year=1985)
        cls.v1 = Visit.objects.create(patient=cls.p1, visit_year=2025, visit_date=datetime.date(2025, 3, 10), department="内科", doctor="医生甲", diagnosis_code="I10", note="初诊")
        cls.v2 = Visit.objects.create(patient=cls.p1, visit_year=2025, visit_date=datetime.date(2025, 5, 20), department="心内科", doctor="医生乙", diagnosis_code="I25.1", note="")
        cls.v3 = Visit.objects.create(patient=cls.p1, visit_year=2024, visit_date=datetime.date(2024, 11, 2), department="内科", doctor="医生甲", diagnosis_code="E11.9", note="随访")
        cls.v4 = Visit.objects.create(patient=cls.p2, visit_year=2026, visit_date=datetime.date(2026, 1, 15), department="呼吸科", doctor="医生丙", diagnosis_code="J45.9", note="")
        cls.l1 = LabResult.objects.create(visit=cls.v1, patient=cls.p1, result_year=2025, test_code="HGB", value_num="135.50", unit="g/L", flag="N", result_at=datetime.datetime(2025, 3, 10, 9, 0, 0))
        cls.l2 = LabResult.objects.create(visit=cls.v1, patient=cls.p1, result_year=2025, test_code="CRP", value_num="18.20", unit="mg/L", flag="H", result_at=datetime.datetime(2025, 3, 10, 10, 0, 0))
        cls.l3 = LabResult.objects.create(visit=cls.v2, patient=cls.p1, result_year=2025, test_code="HGB", value_num="99.00", unit="g/L", flag="L", result_at=datetime.datetime(2025, 5, 20, 8, 30, 0))
        cls.l4 = LabResult.objects.create(visit=cls.v4, patient=cls.p2, result_year=2026, test_code="CRP", value_num="2.00", unit="mg/L", flag="N", result_at=datetime.datetime(2026, 1, 15, 8, 0, 0))
        cls.l5 = LabResult.objects.create(visit=cls.v4, patient=cls.p2, result_year=2025, test_code="GLU", value_num="6.10", unit="mmol/L", flag="H", result_at=datetime.datetime(2025, 12, 31, 23, 0, 0))
        cls.c = Client()

    def j(self, resp):
        return json.loads(resp.content.decode("utf-8"))

    def test_01_healthz(self):
        r = self.c.get("/healthz")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.j(r), {"status": "ok"})

    def test_02_visits_list_shape_and_defaults(self):
        r = self.c.get("/api/visits")
        self.assertEqual(r.status_code, 200)
        d = self.j(r)
        self.assertEqual(d["page"], 1)
        self.assertEqual(d["page_size"], 20)
        self.assertEqual(d["total"], 4)
        self.assertEqual(len(d["items"]), 4)
        it = d["items"][0]
        for k in ("id", "patient_id", "patient_name", "mrn", "visit_year", "visit_date", "department", "doctor", "diagnosis_code", "note"):
            self.assertIn(k, it)
        self.assertEqual([x["id"] for x in d["items"]], [self.v4.id, self.v2.id, self.v1.id, self.v3.id])

    def test_03_visits_filter_patient_and_order(self):
        r = self.c.get("/api/visits?patient_id=%d&order=asc" % self.p1.id)
        d = self.j(r)
        self.assertEqual(d["total"], 3)
        self.assertEqual([x["id"] for x in d["items"]], [self.v3.id, self.v1.id, self.v2.id])
        self.assertTrue(all(x["patient_name"] == "测试甲" for x in d["items"]))
        r = self.c.get("/api/visits?patient_id=%d&order=desc" % self.p1.id)
        self.assertEqual([x["id"] for x in self.j(r)["items"]], [self.v2.id, self.v1.id, self.v3.id])

    def test_04_visits_filter_year(self):
        r = self.c.get("/api/visits?year=2025")
        d = self.j(r)
        self.assertEqual(d["total"], 2)
        self.assertEqual(sorted(x["id"] for x in d["items"]), sorted([self.v1.id, self.v2.id]))
        r = self.c.get("/api/visits?year=2025&patient_id=%d" % self.p2.id)
        self.assertEqual(self.j(r)["total"], 0)
        self.assertEqual(self.j(r)["items"], [])

    def test_05_visits_pagination_and_validation(self):
        r = self.c.get("/api/visits?page=2&page_size=1&order=asc")
        d = self.j(r)
        self.assertEqual(d["page"], 2)
        self.assertEqual(d["page_size"], 1)
        self.assertEqual(d["total"], 4)
        self.assertEqual([x["id"] for x in d["items"]], [self.v1.id])
        for q in ("page=0", "page=abc", "page_size=0", "page_size=101", "order=sideways", "patient_id=x", "year=99"):
            self.assertEqual(self.c.get("/api/visits?" + q).status_code, 400, q)

    def test_06_visit_detail(self):
        r = self.c.get("/api/visits/%d" % self.v1.id)
        self.assertEqual(r.status_code, 200)
        d = self.j(r)
        self.assertEqual(d["visit"]["id"], self.v1.id)
        self.assertEqual(d["visit"]["patient_name"], "测试甲")
        self.assertEqual(d["lab_count"], 2)
        self.assertEqual([x["id"] for x in d["labs"]], [self.l2.id, self.l1.id])
        self.assertEqual(d["labs"][0]["flag"], "H")
        self.assertEqual(d["labs"][0]["result_at"], "2025-03-10 10:00:00")
        self.assertEqual(self.c.get("/api/visits/999999").status_code, 404)
        self.assertEqual(self.j(self.c.get("/api/visits/999999"))["error"]["code"], "not_found")

    def test_07_labs_filters(self):
        r = self.c.get("/api/labs?flag=H")
        d = self.j(r)
        self.assertEqual(d["total"], 2)
        self.assertEqual([x["id"] for x in d["items"]], [self.l5.id, self.l2.id])
        r = self.c.get("/api/labs?year=2025&test_code=HGB")
        d = self.j(r)
        self.assertEqual(d["total"], 2)
        self.assertEqual([x["id"] for x in d["items"]], [self.l3.id, self.l1.id])
        r = self.c.get("/api/labs?year=2025&test_code=HGB&page=2&page_size=1")
        d = self.j(r)
        self.assertEqual(d["total"], 2)
        self.assertEqual([x["id"] for x in d["items"]], [self.l1.id])

    def test_08_labs_invalid_flag(self):
        self.assertEqual(self.c.get("/api/labs?flag=X").status_code, 400)
        self.assertEqual(self.j(self.c.get("/api/labs?flag=X"))["error"]["code"], "invalid_parameter")
        self.assertEqual(self.c.get("/api/labs?year=20x").status_code, 400)

    def test_09_abnormal_labs(self):
        r = self.c.get("/api/labs/abnormal?limit=2")
        d = self.j(r)
        self.assertEqual(d["count"], 2)
        self.assertEqual([x["id"] for x in d["items"]], [self.l5.id, self.l3.id])
        r = self.c.get("/api/labs/abnormal?year=2025")
        d = self.j(r)
        self.assertEqual(d["count"], 3)
        self.assertEqual([x["id"] for x in d["items"]], [self.l5.id, self.l3.id, self.l2.id])
        self.assertTrue(all(x["flag"] != "N" for x in d["items"]))
        r = self.c.get("/api/labs/abnormal?year=2026")
        self.assertEqual(self.j(r)["count"], 0)
        self.assertEqual(self.c.get("/api/labs/abnormal?limit=201").status_code, 400)

    def test_10_patient_summary(self):
        r = self.c.get("/api/patients/%d/summary" % self.p1.id)
        self.assertEqual(r.status_code, 200)
        d = self.j(r)
        self.assertEqual(d["patient_id"], self.p1.id)
        self.assertEqual(d["mrn"], "MRN90000001")
        self.assertEqual(d["visit_count"], 3)
        self.assertEqual(d["latest_visit_date"], "2025-05-20")
        self.assertEqual(d["latest_visit_id"], self.v2.id)
        self.assertEqual(d["labs_count"], 3)
        self.assertEqual(d["abnormal_count"], 2)
        self.assertEqual(d["visits_by_year"], {"2024": 1, "2025": 2})
        self.assertEqual(self.c.get("/api/patients/999999/summary").status_code, 404)

    def test_11_create_visit(self):
        body = {"patient_id": self.p2.id, "visit_date": "2026-02-03", "department": "外科", "doctor": "医生丁", "diagnosis_code": "K35.8", "note": "新诊"}
        r = self.c.post("/api/visits", data=json.dumps(body), content_type="application/json")
        self.assertEqual(r.status_code, 201)
        d = self.j(r)
        v = d["visit"]
        self.assertEqual(v["patient_id"], self.p2.id)
        self.assertEqual(v["visit_year"], 2026)
        self.assertEqual(v["visit_date"], "2026-02-03")
        self.assertEqual(v["department"], "外科")
        self.assertEqual(Visit.objects.filter(pk=v["id"]).count(), 1)
        r2 = self.c.get("/api/visits/%d" % v["id"])
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(self.j(r2)["visit"]["diagnosis_code"], "K35.8")

    def test_12_create_visit_validation(self):
        bad = [
            {"patient_id": self.p2.id},
            {"patient_id": self.p2.id, "visit_date": "2026-13-40", "department": "内科", "doctor": "医生甲", "diagnosis_code": "I10"},
            {"patient_id": self.p2.id, "visit_date": "2026-02-03", "department": "", "doctor": "医生甲", "diagnosis_code": "I10"},
            {"patient_id": 999999, "visit_date": "2026-02-03", "department": "内科", "doctor": "医生甲", "diagnosis_code": "I10"},
        ]
        self.assertEqual(self.c.post("/api/visits", data=json.dumps(bad[0]), content_type="application/json").status_code, 400)
        self.assertEqual(self.c.post("/api/visits", data=json.dumps(bad[1]), content_type="application/json").status_code, 400)
        self.assertEqual(self.c.post("/api/visits", data=json.dumps(bad[2]), content_type="application/json").status_code, 400)
        r = self.c.post("/api/visits", data=json.dumps(bad[3]), content_type="application/json")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.j(r)["error"]["code"], "not_found")
        self.assertEqual(self.c.post("/api/visits", data="{not json", content_type="application/json").status_code, 400)

    def test_13_unknown_route_and_methods(self):
        r = self.c.get("/api/nope")
        self.assertEqual(r.status_code, 404)
        self.assertEqual(self.j(r)["error"]["code"], "not_found")
        r = self.c.post("/healthz")
        self.assertEqual(r.status_code, 405)
        self.assertEqual(self.j(r)["error"]["code"], "method_not_allowed")
        r = self.c.delete("/api/visits")
        self.assertEqual(r.status_code, 405)

    def test_14_boom_returns_500(self):
        c = Client(raise_request_exception=False)
        r = c.get("/api/ops/boom")
        self.assertEqual(r.status_code, 500)
