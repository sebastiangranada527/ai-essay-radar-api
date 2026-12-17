# API del Radar de Ensayos (Python)

Port a Python (FastAPI + MongoDB, publicable en Vercel) de la lógica de [AI Essay Radar](../ai-essay-radar) (Next.js).
Trabajo final del curso Backend con Python. Ingesta feeds RSS/Atom, arma un Top 20 con un evaluador simulado
determinista, gestiona el estado de lectura y genera el «raw» en markdown de los ensayos leídos.
El diseño completo está en [`docs/ARQUITECTURA.md`](docs/ARQUITECTURA.md); decisiones en [`DECISIONES.md`](DECISIONES.md); publicación en [`DESPLIEGUE.md`](DESPLIEGUE.md).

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

**Microservicio gRPC de vectores:** ver [`vectors/README.md`](vectors/README.md) (relaciona los ensayos del Top; MVP local).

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

## Pruebas

```bash
.venv/bin/python -m pytest -q      # 146 pruebas, sin base de datos ni red
.venv/bin/ruff check .
SEED_PASSWORD=... python scripts/smoke.py http://127.0.0.1:8000   # contra una API en marcha
```

## Fuera de alcance

Jev/TypeSafe, DeepSeek y CommandCode (solo el proveedor simulado), wiki y GitHub, automatizaciones y workflows, Resend,
Google OAuth, registro público de usuarios.
