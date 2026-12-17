FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 \
    AUTOPOST_HEADLESS=1 \
    AUTOPOST_BROWSER_CHANNEL= \
    AUTOPOST_DATA_DIR=/data
WORKDIR /app
COPY requirements-web.txt .
RUN pip install --no-cache-dir -r requirements-web.txt \
    && playwright install --with-deps chromium \
    && useradd --create-home appuser \
    && mkdir -p /data/uploads \
    && chown -R appuser:appuser /data
COPY main.py webapp.py ./
USER appuser
EXPOSE 8000
CMD ["gunicorn", "--workers", "1", "--threads", "4", "--timeout", "120", "--bind", "0.0.0.0:8000", "webapp:app"]
