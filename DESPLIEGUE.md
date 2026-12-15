# Despliegue: Vercel + MongoDB Atlas

Cada pieza pasa de **por comprobar** a **ejecutado**, **simulado** o **pendiente**, con cómo se comprobó.

| Pieza | Estado | Cómo se comprobó |
| --- | --- | --- |
| Código listo para Vercel (`src/main.py` con `app`, `sys.path`, `/health`, `requirements.txt`, `.python-version`, `.vercelignore`) | ejecutado | 27 pruebas en verde; `src/main.py` se importa desde la raíz sin `src` en la ruta |
| Flujo completo con los repositorios reales | simulado | contra `mongomock`: 201 → 201 → 409 → finish → promote → 204 |
| Repositorio en GitHub sin `.env` | por comprobar | `git ls-files -- .env '*/.env'` no imprime nada |
| Atlas: cluster M0, usuario, Network Access `0.0.0.0/0` | por comprobar | |
| Atlas sembrado (`python src/seed.py` con `MONGO_DB=radar_dev`) | por comprobar | debe imprimir `Base radar_dev: 8 ensayos, 4 usuarios` |
| Proyecto en Vercel con sus variables | por comprobar | |
| `GET /health` → 200 en la URL | por comprobar | |
| `GET /essays` muestra el radar en la URL | por comprobar | |
| Prueba de humo (login → 201 → 201 → 409 → 204) | por comprobar | `python scripts/smoke.py $API` |

URL publicada: _por completar_

## Paso a paso

1. **Atlas:** cluster M0 gratuito, usuario de base con clave alfanumérica, **Network Access** `0.0.0.0/0`,
   Connect → Drivers → copia la URI. Si la clave tiene `@ : / + & %`, codifícala:
   `python -c "from urllib.parse import quote_plus as q; print(q('CLAVE'))"`.
2. **Sembrar** (desde tu máquina, una vez por base): en `.env`, pon `MONGO_URI` (Atlas), `MONGO_DB=radar_dev` y
   `SEED_PASSWORD`, y corre `python src/seed.py`. Para Preview, repite con `MONGO_DB=radar_preview_dev`.
3. **Vercel:** Add New → Project → este repositorio (Root Directory: la raíz). Settings → Environment Variables:

   | Variable | Production | Preview |
   | --- | --- | --- |
   | `MONGO_URI` | URI de Atlas | URI de Atlas (idealmente con otro usuario) |
   | `MONGO_DB` | `radar_dev` | `radar_preview_dev` |
   | `JWT_SECRET` | nueva: `python -c "import secrets; print(secrets.token_hex(32))"` | otra distinta |
   | `ALLOWED_ORIGIN_REGEX` (opcional) | `^https://[a-z0-9-]+\.vercel\.app$` | igual |

   `SEED_PASSWORD` **no** va a Vercel. Un cambio de variables solo vale para el **próximo** despliegue.
4. **Comprobar:**
   ```bash
   export API=https://<tu-proyecto>.vercel.app
   curl -i $API/health
   curl $API/essays
   SEED_PASSWORD=... python scripts/smoke.py $API
   ```
   A mano, el criterio 2:
   ```bash
   TOKEN=$(curl -s -X POST $API/token -d "username=lector.juan@radar.example&password=$SEED_PASSWORD" | python -c "import sys,json;print(json.load(sys.stdin)['access_token'])")
   curl -i -X POST $API/readings -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d '{"slug":"how-to-do-great-work"}'           # 201
   curl -i -X POST $API/readings -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d '{"slug":"you-and-your-research"}'          # 201
   curl -i -X POST $API/readings -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" -d '{"slug":"politics-and-the-english-language"}'  # 409
   curl -i -X DELETE $API/readings/<id> -H "Authorization: Bearer $TOKEN"                                                                             # 204
   ```
5. **Sin secretos:** `git ls-files -- .env '*/.env'` no imprime nada y
   `git grep -n -i -E "mongodb\+srv|JWT_SECRET="` solo muestra `.env.example` (sin valor).

## Si algo falla

- **500 o `ModuleNotFoundError`:** falta la línea de `sys.path` al inicio de `src/main.py`.
- **404 en todo:** Vercel no encontró `src/main.py`; revisa el Root Directory.
- **`/health` responde y `/essays` da 503:** la función no llega a Atlas. Revisa la clave (¿codificada?), Network Access,
  el nombre `MONGO_URI` y que volviste a desplegar después de cambiar las variables.
- **401 al iniciar sesión:** esa base no está sembrada o `SEED_PASSWORD` no es la misma con la que sembraste.
- **Se subió un `.env`:** cambia la clave de Atlas y `JWT_SECRET`; ignorarlo después no lo saca del historial.

## Límites conocidos

- La regla de 2 por día se comprueba con «contar y luego insertar»: dos pedidos exactamente simultáneos de la misma persona
  podrían pasar ambos. Para cerrarlo haría falta un contador atómico por persona y día (`$inc` con filtro `$lt`).
