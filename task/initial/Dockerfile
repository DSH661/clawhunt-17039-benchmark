# Reference only — not executed on the authoring host (no Docker); see task/docs/repro.md for native PG16 steps.
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV PYTHONUTF8=1 EMR_DB_HOST=db EMR_DB_PORT=5432 EMR_DB_USER=postgres EMR_DB_NAME=emr
EXPOSE 8000
CMD ["sh", "-c", "python manage.py migrate --noinput && python manage.py runserver 0.0.0.0:8000 --noreload"]
