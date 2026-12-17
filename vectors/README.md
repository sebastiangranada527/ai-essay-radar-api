# Microservicio de vectores (gRPC) — MVP

Relaciona los ensayos del Top por su contenido. Contrato: [`radar_vectors.proto`](radar_vectors.proto).

```
GET /ranking (API) ──▶ demo.py ──gRPC──▶ server.py ──▶ descarga y fragmenta cada ensayo ──▶ MongoDB Atlas (essay_vectors)
```

Cada ensayo se descarga desde su página (`fetcher.py`: robots.txt, User-Agent propio, 2 MB y 10 s como máximo, sin
direcciones internas), se extrae el cuerpo con trafilatura y se parte en fragmentos de ~250 palabras. Se guardan solo los
vectores y un extracto de 220 caracteres por fragmento; el texto completo nunca se guarda ni se devuelve. Cada ensayo queda
como `completo`, `parcial` (muro de pago o extracto) o `solo_resumen` (no se pudo leer).

| RPC | Qué hace |
| --- | --- |
| `IndexEssays` | Guarda un vector por ensayo (idempotente por `essay_id`) |
| `RelatedEssays` | Los k ensayos más parecidos a uno indexado, con las palabras que comparten |
| `SearchByText` | Búsqueda por significado a partir de un texto libre |

## Correrlo con Docker Compose (stack completo)

Necesita Docker y el `.env` con `MONGO_URI` y `SEED_PASSWORD`. Usa la base `radar_docker_dev` y feeds reales, así que no toca
la demo publicada.

```bash
docker compose up -d --build api vectors          # siembra, levanta la API en :8000 y el gRPC en :50061
docker compose run --rm demo                       # ingiere, rankea, descarga e indexa el Top, y consulta
docker compose run --rm demo "inteligencia artificial y educación"
docker compose down                                # apagar
```

Resultado real (2026-12-16): 20 ensayos indexados, 18 con texto completo y 2 parciales.

## Correrlo sin Docker

```bash
pip install -r requirements-dev.txt
python vectors/server.py                         # escucha en :50061; usa MONGO_URI del .env (sin él, memoria)
python vectors/demo.py "ciencia y cerebro"       # en otra terminal
```

Regenerar los stubs tras cambiar el `.proto`:
`python -m grpc_tools.protoc -Ivectors --python_out=vectors --grpc_python_out=vectors vectors/radar_vectors.proto`

## Siguientes pasos

1. `Embedder` con un modelo multilingüe (multilingual-e5-small) para relacionar por significado, no solo por palabras,
   y entre idiomas.
2. Índice de Atlas Vector Search (`$vectorSearch`) en lugar del coseno en Python.
3. Desplegar en Cloud Run (soporta gRPC) y exponer `GET /essays/{id}/related` y `GET /search` en la API.
