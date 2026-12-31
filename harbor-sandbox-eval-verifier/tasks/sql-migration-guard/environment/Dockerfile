FROM python:3.12.8-slim

WORKDIR /app

RUN pip install --no-cache-dir pytest==8.3.5

COPY billing_migrate.py /app/billing_migrate.py
COPY checks/test_migration.py /app/checks/test_migration.py
