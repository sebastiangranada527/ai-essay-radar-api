# Microservicio de vectores (gRPC) — MVP

Relaciona los ensayos del Top por su contenido. Contrato: [`radar_vectors.proto`](radar_vectors.proto).

```
GET /ranking (API en Vercel) ──▶ demo.py ──gRPC──▶ server.py ──▶ MongoDB Atlas (colección essay_vectors)
```

| RPC | Qué hace |
| --- | --- |
| `IndexEssays` | Guarda un vector por ensayo (idempotente por `essay_id`) |
| `RelatedEssays` | Los k ensayos más parecidos a uno indexado, con las palabras que comparten |
| `SearchByText` | Búsqueda por significado a partir de un texto libre |

## Correrlo

```bash
pip install -r requirements-dev.txt
python vectors/server.py                         # escucha en :50061; usa MONGO_URI del .env (sin él, memoria)
python vectors/demo.py "ciencia y cerebro"       # en otra terminal
```

Regenerar los stubs tras cambiar el `.proto`:
`python -m grpc_tools.protoc -Ivectors --python_out=vectors --grpc_python_out=vectors vectors/radar_vectors.proto`

## Siguientes pasos

1. `Embedder` con un modelo multilingüe (multilingual-e5-small) para relacionar por significado, no solo por palabras.
2. Descargar el texto del ensayo (trafilatura), partirlo en fragmentos y guardar solo vectores y extractos cortos.
3. Índice de Atlas Vector Search (`$vectorSearch`) en lugar del coseno en Python.
4. Desplegar en Cloud Run (soporta gRPC) y exponer `GET /essays/{id}/related` y `GET /search` en la API.
