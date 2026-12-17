# Despliegue: Vercel + MongoDB Atlas, y microservicio gRPC con Docker Compose

Cada pieza pasa de **por comprobar** a **ejecutado**, **simulado** o **pendiente**, con cómo se comprobó.

| Pieza | Estado | Cómo se comprobó |
| --- | --- | --- |
| Código listo para Vercel (`src/main.py` con `app`, `sys.path`, `/health`, `requirements.txt`, `.python-version`, `.vercelignore`) | ejecutado | 148 pruebas en verde; `python -I src/main.py` importa; Vercel construyó sin errores |
| Flujo completo con repositorios en memoria | ejecutado | `pytest tests/test_http.py` en verde |
| Repositorio en GitHub sin `.env` ni secretos | ejecutado | github.com/sebastiangranada527/ai-essay-radar-api; `git ls-files -- .env` vacío; `git grep` solo encuentra `.env.example` sin valor |
| Atlas: cluster M0, usuario, Network Access | ejecutado | 2026-12-16 con `atlas` CLI: proyecto `radar-ensayos`, cluster `radar` (M0, AWS us-east-1), usuario `radar_app`, acceso `0.0.0.0/0` |
| Atlas sembrado (`python src/seed.py --demo`) | ejecutado | imprimió `Base radar_dev: users=2, sources=11, interests=6, essays_created=8, ranking_evaluated=6` |
| Proyecto en Vercel con sus variables | ejecutado | proyecto `ai-essay-radar-api`; `MONGO_URI`, `MONGO_DB=radar_dev`, `JWT_SECRET`, `FEED_MODE=fixture` en Production (sensibles) |
| `GET /health` → 200 en la URL | ejecutado | `scripts/smoke.py`: `GET /health -> 200` |
| Criterio 2 en la URL (token → 201 → 409 → 204) | ejecutado | `scripts/smoke.py` 2026-12-16: 8/8 OK (`/ranking` 200, sin token 401, `/token` 200, 201, 409 «Ya existe una fuente con esa URL.», 204) |
| Interfaz web en la raíz `/` | ejecutado | `GET /` → 200 HTML en la URL publicada; pruebas `test_root_serves_the_web_interface` |
| Despliegue automático desde GitHub | ejecutado | el repo está conectado al proyecto de Vercel; cada push a `main` redespliega (visto en `vercel ls`) |
| Rutas de relaciones en Vercel sin microservicio | ejecutado | `GET /search?q=x` → 503 «El microservicio de vectores no está disponible en este despliegue.»; `/health` sigue en 200 |
| Stack local con Docker Compose (`seed`, `api`, `vectors`) | ejecutado | 2026-12-16: `docker compose up -d --build api vectors`; seed imprimió `Base radar_docker_dev: users=2, sources=11, interests=6` |
| Microservicio gRPC: ingesta real, ranking e indexación | ejecutado | `docker compose run --rm demo`: ingesta completed, 20 en el Top, `IndexEssays` → 20 indexados (18 texto completo, 2 parciales, 0 solo resumen) |
| Búsqueda y relacionados desde la API local | ejecutado | `GET localhost:8000/search?q=inteligencia artificial` → 1.º «La pedagogía en tiempos de inteligencia artificial» (0.224); `/essays/{id}/related` → 200; `POST /vectors/index` como owner → 200 |
| Microservicio publicado en Cloud Run | pendiente | Vercel no aloja servidores gRPC; Cloud Run sí. Falta proyecto GCP, imagen y `VECTORS_ADDR` en Vercel |
| Embeddings multilingües con Gemini | ejecutado | 2026-12-16: `gemini-embedding-001` (768), `POST /vectors/index` → 20 indexados en 108 s; «física cuántica» → 1.º *The vindication of Ernst Mach?* (Aeon, en inglés) |
| Embeddings con Voyage AI | simulado | adaptador y pruebas listos; la cuenta sin método de pago queda en 3 RPM / 10K TPM (429 medido), insuficiente para indexar |
| Índice de Atlas Vector Search | pendiente | hoy el coseno se calcula en Python sobre `essay_vectors` (20 ensayos) |

> **Dado de baja el 2026-12-16**, después de la presentación: se borraron el proyecto de Vercel y el proyecto `radar-ensayos`
> de Atlas (clúster `radar`). La tabla registra cómo estaba todo mientras estuvo publicado.

URL publicada (ya no responde): https://ai-essay-radar-api.vercel.app
Stack local: http://localhost:8000 (API + interfaz) y `localhost:50061` (gRPC), con `docker compose`.

## Paso a paso

1. **Atlas.** Crea un cluster M0, un usuario de base de datos y en Network Access permite `0.0.0.0/0` (Vercel no tiene IP fija).
   Copia la cadena de conexión `mongodb+srv://...` (solo irá al panel de Vercel y a tu `.env` local).
2. **Sembrar.** En tu máquina, con `MONGO_URI`, `JWT_SECRET` y `SEED_PASSWORD` en `.env` y `MONGO_DB=radar_dev`:
   `python src/seed.py --demo`. Solo funciona en bases terminadas en `_dev`.
3. **Repositorio.** Sube el código a GitHub (`.env` está en `.gitignore`).
4. **Vercel.** Importa el repositorio (framework: Other). Detecta `src/main.py` y `requirements.txt`. Define las variables de abajo en
   Settings → Environment Variables y despliega.
5. **Comprobar** con los comandos de más abajo y con `scripts/smoke.py`.

## Variables de entorno (en Vercel)

| Variable | Valor | Nota |
| --- | --- | --- |
| `MONGO_URI` | cadena de Atlas | obligatoria; solo en el panel |
| `MONGO_DB` | `radar_dev` (Production), `radar_preview_dev` (Preview) | debe terminar en `_dev` |
| `JWT_SECRET` | `python -c "import secrets; print(secrets.token_hex(32))"` | una distinta por entorno |
| `FEED_MODE` | `http` (por defecto) o `fixture` | `fixture` usa `data/fixture_feeds` sin red |
| `ALLOWED_ORIGINS` | opcional, separados por coma | CORS |
| `ALLOWED_ORIGIN_REGEX` | opcional | p. ej. `^https://[a-z0-9-]+\.vercel\.app$` |

`SEED_PASSWORD` **nunca** va en Vercel: solo se usa en tu máquina para sembrar y para el humo.

## Comprobar criterios 1 y 2

```bash
API=https://<tu-proyecto>.vercel.app
# Criterio 1
curl -i $API/health                                   # 200 {"status":"ok"}
# Criterio 2
TOKEN=$(curl -s -X POST $API/token -d "username=dueno@radar.example" -d "password=$SEED_PASSWORD" | python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])")
curl -i -X POST $API/sources -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"name":"Prueba","feed_url":"https://example.com/prueba/feed"}'          # 201 (guarda el id)
curl -i -X POST $API/sources -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"name":"Prueba","feed_url":"https://example.com/prueba/feed"}'          # 409 Ya existe una fuente con esa URL.
curl -i -X DELETE $API/sources/<id> -H "Authorization: Bearer $TOKEN"          # 204
# Todo junto
SEED_PASSWORD=... python scripts/smoke.py $API
```

## Microservicio gRPC con Docker Compose

El microservicio (`vectors/`) no va a Vercel: está en `.vercelignore`, y el servidor gRPC necesita una conexión HTTP/2
persistente que las funciones de Vercel no ofrecen. Corre en tu equipo junto con una copia de la API:

```bash
# Requisitos: Docker Desktop abierto y .env con MONGO_URI, JWT_SECRET y SEED_PASSWORD
docker compose up -d --build api vectors   # seed → api (:8000, VECTORS_ADDR=vectors:50061) y vectors (:50061)
docker compose run --rm demo               # ingiere, rankea, descarga e indexa el Top, y consulta
docker compose ps                          # api y vectors en running
curl -s "localhost:8000/search?q=inteligencia%20artificial&k=2"
docker compose down                        # apagar; los datos quedan en Atlas
```

| Base de Atlas | La usa | Feeds |
| --- | --- | --- |
| `radar_dev` | Vercel (demo publicada) | `fixture` |
| `radar_docker_dev` | Docker Compose | `http` (reales) |

Variables: el compose lee `.env` y fija `MONGO_DB=radar_docker_dev` y `FEED_MODE=http`; la API recibe `VECTORS_ADDR`.
El microservicio toma `GEMINI_API_KEY` (o `VOYAGE_API_KEY`) del mismo `.env`; sin ninguna usa vectores de palabras.
Ninguna imagen copia el `.env` (`.dockerignore`): los secretos entran solo en tiempo de ejecución.

Para publicarlo (pendiente): construir `vectors/Dockerfile`, desplegarlo en Cloud Run con `MONGO_URI` y `MONGO_DB`, y
definir en Vercel `VECTORS_ADDR=<servicio>.run.app:443` (el cliente usaría un canal seguro en lugar de `insecure_channel`).

## Verificar que no hay secretos

```bash
git ls-files -- .env '*/.env'                         # no debe imprimir nada
git grep -n -i -E "mongodb\+srv|JWT_SECRET="          # solo debe aparecer en .env.example y documentación, sin valores
```

## Si algo falla

| Síntoma | Causa probable |
| --- | --- |
| 503 en todo menos `/health` | falta `MONGO_URI`, Network Access de Atlas no permite a Vercel, o `MONGO_DB` no termina en `_dev` (ver los logs de la función) |
| 500 al hacer login | falta `JWT_SECRET` |
| 401 en `/token` | no sembraste esa base, o `SEED_PASSWORD` distinta a la de la siembra |
| `/ranking` → 404 | normal hasta correr `POST /ranking/runs` (o sembrar con `--demo`) |
| Ingesta falla por fuente | feeds reales sin red o bloqueados; prueba con `FEED_MODE=fixture` |
| `localhost:8000` no responde | Docker Desktop cerrado o stack apagado: `docker compose up -d` |
| `/search` o `/related` → 503 en local | el contenedor `vectors` no está arriba: `docker compose up -d vectors` |
| `/essays/{id}/related` → 404 | el Top cambió desde la última indexación: `POST /vectors/index` (botón «Indexar Top») |
| `ModuleNotFoundError` en Vercel | el punto de entrada no es `src/main.py`, o falta algo en `requirements.txt` |
