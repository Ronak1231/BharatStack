FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY requirements.txt requirements-playwright.txt ./
RUN pip install -r requirements.txt

# Optional JS rendering (needs ~1GB RAM; NOT for Render free):
#   docker build --build-arg WITH_PLAYWRIGHT=true .
ARG WITH_PLAYWRIGHT=false
RUN if [ "$WITH_PLAYWRIGHT" = "true" ]; then pip install -r requirements-playwright.txt && playwright install --with-deps chromium; fi

COPY . .
RUN useradd -m app && chown -R app /app
USER app

EXPOSE 8000
# Migrations, superadmin, and sample demo tenant are idempotent; automatically run on boot.
CMD ["sh", "-c", "alembic upgrade head && python -m app.cli bootstrap && python -m app.cli seed-tandoor && uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers --forwarded-allow-ips='*'"]
