# Despliegue: Vercel + MongoDB Atlas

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

URL publicada: https://ai-essay-radar-api.vercel.app (docs interactivas en `/docs`)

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
| `ModuleNotFoundError` en Vercel | el punto de entrada no es `src/main.py`, o falta algo en `requirements.txt` |
