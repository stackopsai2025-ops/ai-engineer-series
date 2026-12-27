# TODO 3: write the Dockerfile. Follow the video. The finished order is:
#   1. FROM python:3.12-slim
#   2. ENV: PYTHONDONTWRITEBYTECODE=1, PYTHONUNBUFFERED=1, APP_ENV=prod,
#           DB_PATH=/data/agent.db, POLICY_PATH=/app/policy.md
#   3. RUN: make a normal user (uid 10001), and a /data folder that user owns
#   4. WORKDIR /app
#   5. COPY requirements.txt, then RUN pip install --no-cache-dir -r requirements.txt
#   6. COPY . .      (the libraries come first so they are cached)
#   7. USER appuser, EXPOSE 8000
#   8. HEALTHCHECK that asks /health using python (the slim image has no curl)
#   9. CMD: python -m uvicorn main:app --host 0.0.0.0 --port 8000
#   No secrets in this file. Ever.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_ENV=prod \
    DB_PATH=/data/agent.db \
    POLICY_PATH=/app/policy.md

RUN useradd --uid 10001 --create-home appuser \
    && mkdir /data \
    && chown appuser /data

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

USER appuser
EXPOSE 8000


HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=2)"]

CMD ["python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]