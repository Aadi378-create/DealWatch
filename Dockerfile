FROM python:3.14-slim

ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PORT=8080
WORKDIR /app
COPY requirements-web.txt .
RUN pip install --no-cache-dir -r requirements-web.txt gunicorn==27.0.1
COPY dealwatch/ dealwatch/
USER 65532:65532

CMD ["sh", "-c", "exec gunicorn --bind 0.0.0.0:${PORT} --workers 1 --threads 4 'dealwatch.web:create_app(db_path=\"/tmp/dealwatch.sqlite3\")'"]
