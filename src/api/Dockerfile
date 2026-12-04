# imagen de la API para Cloud Run. se construye desde src/api: docker build -t embercast-api src/api
FROM python:3.12-slim

WORKDIR /srv
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app ./app

# en Cloud Run el disco es temporal: los datos se bajan de R2 a /tmp al arrancar (ver app/sincronizar.py)
ENV DATA_DIR=/tmp/data PYTHONUNBUFFERED=1
CMD exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}
