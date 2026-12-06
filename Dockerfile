FROM python:3.12.8-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# One command: audit 20,000 synthetic calls end-to-end, print report (~10-40 s)
CMD ["python", "-m", "voiceaudit", "run", "--calls", "20000", "--out", "out"]
