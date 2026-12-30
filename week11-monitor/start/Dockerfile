# Week 10: package the agent so it runs the same on your laptop, in CI and on AWS.

FROM python:3.12-slim

# Don't write .pyc files; print logs straight away instead of holding them back.
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    APP_ENV=prod \
    DB_PATH=/data/agent.db \
    POLICY_PATH=/app/policy.md

# Never run as root inside a container. Make a normal user, and a folder it can write to.
RUN useradd --uid 10001 --create-home appuser \
    && mkdir /data \
    && chown appuser /data

WORKDIR /app

# Install the libraries FIRST. This layer only rebuilds when requirements.txt changes,
# so a code change doesn't reinstall everything.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Now the code. (.dockerignore keeps .env, *.db and .git out.)
COPY . .

USER appuser
EXPOSE 8000

# The slim image has no curl, so use Python to ask /health.
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://localhost:8000/health', timeout=2)"]

# No secrets here. They arrive as environment variables when the container starts.
CMD ["python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
