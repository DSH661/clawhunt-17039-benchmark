"""EMR 核心模型（initial 基线：外键均未建索引 db_index=False，是性能瓶颈之一）。"""
from django.db import models


class Patient(models.Model):
    mrn = models.CharField(max_length=32, unique=True)
    name = models.CharField(max_length=80)
    gender = models.CharField(max_length=8, default="U")
    birth_year = models.IntegerField(default=1980)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "patients"


class Visit(models.Model):
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, db_column="patient_id", db_index=False, related_name="visits")
    visit_year = models.IntegerField()
    visit_date = models.DateField()
    department = models.CharField(max_length=48)
    doctor = models.CharField(max_length=64)
    diagnosis_code = models.CharField(max_length=24)
    note = models.CharField(max_length=500, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "visits"


class LabResult(models.Model):
    visit = models.ForeignKey(Visit, on_delete=models.CASCADE, db_column="visit_id", db_index=False, related_name="labs")
    patient = models.ForeignKey(Patient, on_delete=models.CASCADE, db_column="patient_id", db_index=False, related_name="labs")
    result_year = models.IntegerField()
    test_code = models.CharField(max_length=24)
    value_num = models.DecimalField(max_digits=10, decimal_places=2)
    unit = models.CharField(max_length=16, default="")
    flag = models.CharField(max_length=2, default="N")  # N normal | H high | L low
    result_at = models.DateTimeField()

    class Meta:
        db_table = "lab_results"


class AuditLog(models.Model):
    actor = models.CharField(max_length=64, default="system")
    action = models.CharField(max_length=64)
    object_type = models.CharField(max_length=48, default="")
    object_id = models.CharField(max_length=64, default="")
    detail = models.CharField(max_length=500, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "audit_logs"
