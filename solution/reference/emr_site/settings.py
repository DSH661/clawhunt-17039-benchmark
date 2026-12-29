"""EMR 病历调阅平台 settings（initial 基线：故意保守的默认配置，待性能与容量改造）。"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.environ.get("EMR_SECRET_KEY", "dev-only-insecure-emr-key-change-me")
DEBUG = os.environ.get("EMR_DEBUG", "1") == "1"
ALLOWED_HOSTS = ["*"]
INSTALLED_APPS = ["records"]
MIDDLEWARE = ["django.middleware.common.CommonMiddleware"]
ROOT_URLCONF = "emr_site.urls"
WSGI_APPLICATION = "emr_site.wsgi.application"
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("EMR_DB_NAME", "emr_dev"),
        "USER": os.environ.get("EMR_DB_USER", "postgres"),
        "PASSWORD": os.environ.get("EMR_DB_PASSWORD", ""),
        "HOST": os.environ.get("EMR_DB_HOST", "127.0.0.1"),
        "PORT": os.environ.get("EMR_DB_PORT", "54329"),
        "CONN_MAX_AGE": 0,  # reference: runserver uses a thread per request; keep connections bounded (set >0 only behind a bounded WSGI worker/pool)
        "OPTIONS": {"options": "-c statement_timeout=5000 -c application_name=emr_api"},
    }
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = False
APPEND_SLASH = False
DATA_UPLOAD_MAX_MEMORY_SIZE = 1048576
