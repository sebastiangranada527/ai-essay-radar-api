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

## Modelo de embeddings

El puerto `Embedder` tiene tres adaptadores; `build_embedder()` elige según el `.env`:

| Proveedor | Clase | Modelo | Dimensiones | Fragmento | Cuándo se usa |
| --- | --- | --- | --- | --- | --- |
| Gemini (Google AI Studio) | `GeminiEmbedder` | gemini-embedding-001 | 768 | ~800 palabras | hay `GEMINI_API_KEY` (preferido) |
| Voyage AI | `VoyageEmbedder` | voyage-4-lite | 1024 | ~250 palabras | `EMBEDDINGS_PROVIDER=voyage` o solo `VOYAGE_API_KEY` |
| Ninguno (sin red) | `HashingEmbedder` | bolsa de palabras | 4096 | ~250 palabras | sin claves; lo usan las pruebas |

Cada documento guarda el campo `model`; solo se comparan vectores del mismo modelo. Al cambiar de proveedor hay que
reindexar (botón **Indexar Top** o `POST /vectors/index`).

Límites medidos el 2026-12-16: Gemini gratis admite 100 textos por minuto (indexar el Top: ~108 s); Voyage sin tarjeta,
3 peticiones y 10.000 tokens por minuto (no alcanza para un ensayo largo). Ambos adaptadores esperan y reintentan ante 429.

**Cómo leer el puntaje con Gemini:** la similitud coseno de textos del mismo dominio se mueve entre ~0,55 y ~0,80; lo que
importa es el orden y la distancia al resto, no el número aislado. Ejemplo real: «física cuántica» → *The vindication of
Ernst Mach?* (Aeon, 0,685), aunque el ensayo está en inglés.

## Siguientes pasos

1. Índice de Atlas Vector Search (`$vectorSearch`) en lugar del coseno en Python.
2. Desplegar en Cloud Run (soporta gRPC) y exponer `GET /essays/{id}/related` y `GET /search` en la API.
