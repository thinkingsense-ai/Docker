FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends postgresql-client && rm -rf /var/lib/apt/lists/*
COPY harness.py /app/harness.py
USER nobody
ENTRYPOINT ["python3", "/app/harness.py"]
