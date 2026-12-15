# API del Radar de Ensayos

Backend en Python (FastAPI + MongoDB) del [Radar de Ensayos](https://github.com/sebastiangranada527/ai-essay-radar): el Top 20 de ensayos
de alto valor y las lecturas de cada persona. Es el trabajo final del curso **Backend con Python**: aplica al radar
la estructura de la API del café (capas, JWT, Strategy, Adapter) y se publica en Vercel con MongoDB Atlas.

| Café (curso) | Radar (esta API) |
| --- | --- |
| `GET /preparations`: la carta, pública | `GET /essays`: el Top 20 (puntaje ≥ 65), público |
| `POST /reservations` | `POST /readings`: empezar a leer un ensayo |
| Máximo 2 tazas por persona al día (409) | **Máximo 2 lecturas profundas por persona al día (409)** |
| La prensa francesa no se reserva (409) | Un ensayo fuera del radar no se lee (409) |
| barista / customer | `curator` (ve todas las lecturas) / `reader` (solo las suyas) |
| Tipos `regular` / `tasting` (Strategy) | Tipos `deep` (2 al día) / `skim` (5 al día) |
| — | **Regla editorial:** solo un ensayo efectivamente leído pasa a la wiki (`/promote`, 409 si no) |

## Rutas

| Método | Ruta | Token | Respuestas |
| --- | --- | --- | --- |
| GET | `/health` | no | 200 |
| GET | `/essays`, `/essays/{slug}` | no | 200, 404 |
| POST | `/token` (form: `username`, `password`) | no | 200, 401 |
| POST | `/readings` `{"slug", "kind": "deep"\|"skim"}` | sí | 201, 401, 404, 409, 422 |
| GET | `/readings`, `/readings/{id}` | sí | 200, 401, 403, 404 |
| POST | `/readings/{id}/finish` | sí | 200, 409 |
| POST | `/readings/{id}/promote` | sí | 200, 409 |
| DELETE | `/readings/{id}` | sí | 204, 403, 404, 409 |
| — | si MongoDB no responde | — | 503 |

La documentación interactiva queda en `/docs`.

## Capas

| Capa | Archivos | Pregunta | Respuestas |
| --- | --- | --- | --- |
| Ruta (controlador) | `main.py`, `schemas.py` | ¿el pedido tiene forma válida? | 401, 422; traduce excepciones |
| Servicio (modelo) | `service.py`, `policies.py` | ¿se permite? | 404, 409, 403 |
| Repositorio (adaptador) | `*_repo.py` | ¿cómo se guarda? | operaciones de MongoDB |

## En tu máquina

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env            # completa MONGO_URI, JWT_SECRET y SEED_PASSWORD
python src/seed.py              # siembra ensayos y usuarios en radar_dev
uvicorn main:app --app-dir src --port 8000
python -m pytest                # 27 pruebas, sin base: usan dobles en memoria
```

Usuarios de práctica (`data/seed_users.json`), todos con la clave `SEED_PASSWORD`: `curadora@radar.example`,
`lectora.ana@radar.example`, `lector.juan@radar.example`, `lectora.sofia@radar.example`.

Los puntajes de `data/seed_essays.json` son fijos y de ejemplo: esta API no llama a la IA. En el proyecto de Next.js
los calcula el pipeline de ranking.

Despliegue: [DESPLIEGUE.md](DESPLIEGUE.md). Decisiones: [DECISIONES.md](DECISIONES.md).
