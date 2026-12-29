# Reference only — not executed on the authoring host (no make/Docker).
.PHONY: migrate seed test run
migrate:
	python manage.py migrate --noinput
seed:
	python scripts/seed.py
test:
	python manage.py test tests.legacy -v 1
run:
	python manage.py runserver 127.0.0.1:8000 --noreload
