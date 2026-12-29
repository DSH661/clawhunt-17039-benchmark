from django.urls import path, re_path
from records import views

urlpatterns = [
    path("healthz", views.healthz),
    path("api/visits", views.visits_collection),
    re_path(r"^api/visits/(?P<vid>[^/]+)$", views.visit_detail),
    path("api/labs", views.labs_collection),
    path("api/labs/abnormal", views.labs_abnormal),
    re_path(r"^api/patients/(?P<pid>[^/]+)/summary$", views.patient_summary),
    path("api/ops/boom", views.ops_boom),
    re_path(r"^.*$", views.not_found_route),
]
