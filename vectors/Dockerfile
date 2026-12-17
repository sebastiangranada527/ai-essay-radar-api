# Microservicio gRPC de vectores
FROM python:3.12-slim
WORKDIR /app
COPY vectors/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY vectors ./vectors
EXPOSE 50061
CMD ["python", "vectors/server.py"]
