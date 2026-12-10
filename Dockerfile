# Fit-Out Preflight API (optional container; App Service code deploy is the main plan, see docs/deployment.md)
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Code, plus the saved extraction results and sample PDFs that EXTRACTION_MODE=saved needs (.dockerignore drops the rest)
COPY . .

# Database and uploaded files live in /data: mount a volume there so they survive restarts
ENV DATABASE_URL=sqlite:////data/fitout.db \
    LOCAL_STORAGE_DIR=/data/storage \
    PYTHONUNBUFFERED=1
RUN mkdir -p /data

EXPOSE 8000
CMD ["python", "-m", "uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
