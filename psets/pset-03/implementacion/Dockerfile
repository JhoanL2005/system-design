# ReservaU v3: la simulación de los 11 escenarios por HTTP simulado (solo biblioteca estándar).
#   docker build -t reservau-v3 .
#   docker run --rm reservau-v3
FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY . .
CMD ["python", "simulacion.py"]
