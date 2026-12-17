# API del Radar de Ensayos (Python)

Port a Python (FastAPI + MongoDB, publicable en Vercel) de la lógica de [AI Essay Radar](../ai-essay-radar) (Next.js).
Trabajo final del curso Backend con Python. Ingesta feeds RSS/Atom, arma un Top 20 con un evaluador simulado
determinista, gestiona el estado de lectura y genera el «raw» en markdown de los ensayos leídos.
El diseño completo está en [`docs/ARQUITECTURA.md`](docs/ARQUITECTURA.md); decisiones en [`DECISIONES.md`](DECISIONES.md); publicación en [`DESPLIEGUE.md`](DESPLIEGUE.md).

> **Estado: proyecto finalizado y despliegue dado de baja (2026-12-16).** El trabajo se presentó y aprobó su revisión en vivo.
> Después se borraron el proyecto de Vercel (https://ai-essay-radar-api.vercel.app ya no responde) y el clúster de
> MongoDB Atlas. El código, las pruebas y la documentación quedan aquí como registro; para volver a correrlo, sigue
> «Correr en local» o «Correr con Docker Compose» con tu propia base de MongoDB.

## Del módulo TypeScript al módulo Python

| TypeScript | Python (`src/`) |
| --- | --- |
| `lib/url.ts`, `lib/feed-text.ts` | `text.py` |
| `sources/parser.ts`, `fetcher.ts`, `ingest.ts`, `catalog.ts` | `feeds.py`, `catalog.py`, `sources_service.py` |
| `ranking/prefilter.ts` | `prefilter.py` (sin Jev) |
| `ai/mock-provider.ts` | `evaluation.py` |
| `ranking/engine.ts`, `run.ts` | `ranking.py`, `ranking_service.py` |
| `reading/*` | `reading_rules.py`, `reading_service.py` |
| `processing/*` | `processing.py`, `processing_service.py` |
| Google OAuth | JWT: `security.py`, `auth.py`, `POST /token` |

## Rutas

Roles: `owner` puede todo; `guest` solo consulta (cualquier mutación → 403 «Tu rol solo puede consultar»).

| Método | Ruta | Auth | Respuesta |
| --- | --- | --- | --- |
| GET | `/health` | no | 200 |
| POST | `/token` (form OAuth2) | no | 200 / 401 |
| GET | `/ranking` | no | 200 / 404 si aún no hay ranking |
| GET | `/sources` | no | 200 |
| POST | `/sources` | owner | 201 / 409 URL repetida / 422 |
| GET / PATCH / DELETE | `/sources/{id}` | sesión / owner / owner | 200 / 200 / 204 |
| POST | `/sources/{id}/pause`, `/sources/{id}/activate` | owner | 200 |
| POST / GET | `/ingestion/runs` | owner / sesión | 201 (409 sin fuentes activas) / 200 |
| POST / GET | `/ranking/runs` | owner / sesión | 201 (409 sin candidatos) / 200 |
| POST | `/essays/{id}/transitions` `{action}` | owner | 200 / 409 transición inválida |
| POST | `/essays/{id}/rating` `{rating 1-5, note}` | owner | 204 / 409 si no está leído |
| GET | `/reading` | sesión | 200 |
| GET / POST | `/interests` | sesión / owner | 200 |
| POST / GET | `/essays/{id}/draft` | owner / sesión | 201 (409 si no está leído) / 200 |
| POST | `/essays/{id}/draft/finalize` | owner | 200 / 409 |
| POST | `/vectors/index` | owner | 200 (indexa el Top por gRPC) / 503 sin microservicio |
| GET | `/essays/{id}/related` | — | 200 / 404 si no está indexado / 503 sin microservicio |
| GET | `/search?q=` | — | 200 / 503 sin microservicio |

**Microservicio gRPC de vectores:** ver [`vectors/README.md`](vectors/README.md) (relaciona los ensayos del Top; corre con Docker Compose, ver abajo).

**Interfaz web:** la raíz `/` sirve una interfaz mínima (`src/static/app.html`, HTML + JS sin dependencias) para ver el Top, gestionar fuentes, mover ensayos por la máquina de lectura, valorarlos y generar el borrador de wiki. La presentación JSON está en `/info`.

`/docs` (Swagger) está activo. Si MongoDB no responde o falta `MONGO_URI`: 503 genérico, sin detalles.

## Capas

| Capa | Archivos | Regla |
| --- | --- | --- |
| Rutas (controlador) | `main.py`, `schemas.py` | validan forma (422), autentican, traducen excepciones; sin reglas |
| Servicios | `*_service.py` | las reglas del radar; reciben repos, proveedor y reloj por constructor |
| Dominio puro | `text.py`, `feeds.py`, `prefilter.py`, `ranking.py`, `reading_rules.py`, `processing.py`, `evaluation.py` | sin Mongo ni HTTP |
| Repositorios (Adapter) | `*_repo.py`, `connection.py` | solo guardan y leen |
| Transversal | `security.py`, `auth.py`, `settings.py`, `errors.py` | JWT, hash argon2, entorno |

## Correr en local

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
cp .env.example .env        # completa MONGO_URI, JWT_SECRET y SEED_PASSWORD (en MONGO_DB deja radar_dev)
SEED_PASSWORD=... .venv/bin/python src/seed.py --demo   # usuarios, fuentes, temáticas, índices, y un ranking de ejemplo
FEED_MODE=fixture .venv/bin/uvicorn main:app --app-dir src --reload   # abre http://127.0.0.1:8000/docs
```

Usuarios sembrados: `dueno@radar.example` (owner) e `invitado@radar.example` (guest), con la clave de `SEED_PASSWORD`.
`FEED_MODE=fixture` lee `data/fixture_feeds/` (sin red); por defecto (`http`) descarga los feeds reales.

## Correr con Docker Compose (API + microservicio gRPC)

Levanta todo el sistema en tu equipo: la API con la interfaz, el microservicio gRPC de vectores y la siembra. Usa MongoDB
Atlas con la base `radar_docker_dev`, separada de `radar_dev` (la que sirve la demo publicada), y feeds reales.

**Requisitos:** Docker Desktop abierto y un `.env` en la raíz con `MONGO_URI`, `JWT_SECRET` y `SEED_PASSWORD`
(ver `.env.example`; `MONGO_DB` y `FEED_MODE` los fija el compose).

```bash
docker compose up -d --build api vectors   # construye, siembra y levanta: API en :8000, gRPC en :50061
docker compose run --rm demo               # 1.ª vez: ingiere los feeds, rankea, descarga e indexa el Top y consulta
```

Después abre **http://localhost:8000**:

1. En **Top**, la caja de búsqueda consulta por tema (`GET /search`) y cada ensayo tiene un botón **Relacionados**
   (`GET /essays/{id}/related`), los dos vía gRPC.
2. Entrando como `dueno@radar.example`, **Indexar Top** vuelve a descargar e indexar los ensayos (`POST /vectors/index`,
   ~1 minuto).

| Servicio | Qué hace | Puerto |
| --- | --- | --- |
| `seed` | Crea usuarios, fuentes, temáticas e índices; termina y se apaga | — |
| `api` | La misma FastAPI de Vercel, con `VECTORS_ADDR=vectors:50061` | 8000 |
| `vectors` | Microservicio gRPC: descarga, fragmenta, vectoriza y busca | 50061 |
| `demo` | Cliente de línea de comandos (perfil `demo`, solo con `docker compose run`) | — |

Comandos útiles:

```bash
docker compose ps                                   # qué está corriendo
docker compose logs -f api vectors                  # registros
docker compose run --rm demo "memoria y tecnología" # otra búsqueda desde la terminal
docker compose up -d --build vectors                # tras cambiar vectors/
docker compose down                                 # apagar (los datos quedan en Atlas)
```

Si Buscar o Relacionados responden 503, el contenedor `vectors` no está arriba; si Relacionados da 404, el Top cambió:
pulsa **Indexar Top**. Detalles del microservicio en [`vectors/README.md`](vectors/README.md).

## Pruebas

```bash
.venv/bin/python -m pytest -q      # 163 pruebas, sin base de datos ni red
.venv/bin/ruff check .
SEED_PASSWORD=... python scripts/smoke.py http://127.0.0.1:8000   # contra una API en marcha
```

## Fuera de alcance

Jev/TypeSafe, DeepSeek y CommandCode (solo el proveedor simulado), wiki y GitHub, automatizaciones y workflows, Resend,
Google OAuth, registro público de usuarios.
