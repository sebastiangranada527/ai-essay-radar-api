# API FastAPI del Radar (la misma que corre en Vercel)
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt uvicorn grpcio protobuf
COPY src ./src
COPY data ./data
COPY vectors/radar_vectors_pb2.py vectors/radar_vectors_pb2_grpc.py ./vectors/
EXPOSE 8000
CMD ["uvicorn", "main:app", "--app-dir", "src", "--host", "0.0.0.0", "--port", "8000"]
