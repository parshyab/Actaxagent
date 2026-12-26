# Portable image for the ACTA WhatsApp Agent webhook.
# Runs the same on Railway, Render, Fly.io, Cloud Run, or any VPS.
FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# Install deps first for layer caching.
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

# Hosts inject $PORT; default to 8000 for local `docker run`.
EXPOSE 8000
CMD ["sh", "-c", "uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}"]
