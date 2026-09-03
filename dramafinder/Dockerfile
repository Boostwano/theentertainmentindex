FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py finder.py ./
COPY templates/ templates/
COPY static/ static/
EXPOSE 5000
# One worker is plenty for a single user, and a lookup can take up to ~45s when
# TikTok is slow, so give the worker room past that.
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "--workers", "1", "--timeout", "120", "app:app"]
