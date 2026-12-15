# Arquitectura: el Radar de Ensayos en Python

Port a Python (FastAPI + MongoDB, publicable en Vercel) de la lógica del proyecto Next.js `ai-essay-radar`
(`/Users/ikkar/Documents/Github projects/ai-essay-radar/src/modules`). Sigue la estructura del curso Backend con Python
(encuentros E08/E09): rutas delgadas → servicios con las reglas → repositorios (Adapter) sobre MongoDB, JWT, Strategy.

## Qué se porta y qué no

| Módulo TS | En Python | Nota |
| --- | --- | --- |
| `lib/url.ts`, `lib/feed-text.ts` | `text.py` | igual: canonicalizar URL, sanear texto, quitar pie «The post… appeared first on», huella sha256 |
| `sources/parser.ts`, `fetcher.ts`, `ingest.ts`, `catalog.ts` | `feeds.py`, `catalog.py`, `sources_service.py` | RSS 2.0, RDF y Atom con `xml.etree`; HTTP con `urllib` (sin dependencias nuevas); ETag/Last-Modified |
| `ranking/prefilter.ts` | `prefilter.py` | sin Jev (TypeSafe): solo reglas deterministas, cupos y repesca |
| `ai/mock-provider.ts` | `evaluation.py` | solo el proveedor simulado determinista. DeepSeek/CommandCode quedan fuera (y su presupuesto) |
| `ranking/engine.ts`, `run.ts` | `ranking.py`, `ranking_service.py` | triaje → profundo (≥55, máx. 30) → puntuación → Top 20 con piso/techo temático |
| `reading/*`, transiciones del mock repo | `reading_rules.py`, `reading_service.py` | máquina de estados como Strategy, valoración 1–5, intereses con ajuste aprendido, reemplazo en el Top |
| `processing/*` | `processing.py`, `processing_service.py` | borrador simulado → validación → finalizado inmutable (markdown). Sin GitHub |
| `wiki/*`, `automation/*`, `workflows/*`, Resend, Google OAuth | — | fuera de alcance; Google OAuth se reemplaza por JWT (`/token`) como pide el curso |

## Convenciones

- Python 3.12, módulos planos en `src/` importados por nombre (Vercel: `src/main.py` con `sys.path.insert`).
- Comentarios y mensajes al usuario en español; nombres de código en inglés (como el curso).
- Ids: texto `uuid4().hex` en el campo `id` de cada documento (no se expone `_id`; los repos proyectan `{"_id": 0}`).
- Fechas: ISO 8601 UTC en texto (`datetime.now(timezone.utc).isoformat()`). Día del radar: Bogotá (UTC−5 fijo), `YYYY-MM-DD`.
- Reloj inyectable: los servicios reciben `clock: Callable[[], datetime]` (aware UTC), por defecto `utc_now`.
- Errores de dominio (`errors.py`, ya existe): `NotFoundError`→404, `BusinessRuleError`→409, `ForbiddenError`→403.
- Archivos ya existentes que NO se tocan: `settings.py`, `connection.py`, `security.py`, `auth.py`, `errors.py`, `users_repo.py`.
  En `auth.py` cambia solo `ROLES = ("owner", "guest")` y el rol por defecto de `register_user` a `"guest"`.

## Dominio puro (sin Mongo ni HTTP)

### `text.py`
- `canonicalize_http_url(value: str) -> str | None` — solo http/https; sin fragmento; quita `utm_*`, `fbclid`, `gclid`, `mc_cid`, `mc_eid`; host en minúsculas; quita `/` finales del path si len>1.
- `sanitize_feed_text(value: str | None) -> str | None` — mismo orden que `feed-text.ts`; máx. 2000 caracteres.
- `strip_feed_boilerplate(value: str | None) -> str | None`
- `essay_fingerprint(title: str, author: str | None, published_at: str | None) -> str` — sha256 de `norm(title)|norm(author)|día` (NFKD sin diacríticos, minúsculas, no alfanumérico→espacio).
- `utc_now() -> datetime`, `bogota_day(dt: datetime) -> str`.

### `feeds.py`
- `parse_feed(xml: str, language: str) -> list[dict]` — candidatos `{canonical_url, guid, fingerprint, title, author, language, published_at, summary}`; dedup por `canonical_url`; `ValueError("El feed no contiene XML válido.")` / `ValueError("El documento no es un feed RSS o Atom reconocido.")`. Ignora namespaces (`dc:creator`, `content:encoded`, Atom).
- `class HttpFeedClient: fetch(source: dict) -> dict` → `{status: "ok"|"not_modified", http_status, etag, last_modified, candidates}`; envía `If-None-Match`/`If-Modified-Since`, timeout 15 s, máx. 5 MB, User-Agent genérico `EssayRadar/1.0`.
- `class FixtureFeedClient(feeds: dict[str, str])` — mapa `feed_url → xml` para pruebas/demo (URL desconocida → `RuntimeError`).

### `prefilter.py`
Port fiel de `prefilter.ts` sin Jev: `REASON_LABELS`, `REASON_TIERS`, `classify_candidate(essay: dict, now) -> dict {essay, disposition, reasons}`,
`build_candidate_pool(candidates, now, max_per_source=5, limit=55, minimum=20) -> {selected, excluded, review, deferred, recovered}`
(rondas por fuente, repesca por recencia, recuperación de `review` hasta el mínimo). Los ensayos aquí son dicts con
`id, title, author, source_name, canonical_url, summary, published_at, discovered_at, source_topics`.

### `evaluation.py`
- `RADAR_TOPICS` (las 6 temáticas).
- `class MockEvaluationProvider: name = "mock"; evaluate(stage: "triage"|"deep", essay: dict, interests: list[dict]) -> dict` — port exacto
  del algoritmo (byte `digest[offset % len]` de `sha256(f"{seed}:{offset}")`, seed `f"{id}:{title}:{stage}"`). Devuelve el payload
  `{editorial_merit, personal_relevance, editorial_signals, primary_topic, confidence, rationale, strengths, concerns, evidence_sufficient}`.
  `interests` = `[{name, weight}]` activos (peso efectivo).

### `ranking.py`
Constantes `RANKING_THRESHOLD=65`, `RANKING_LIMIT=20`, `EVIDENCE_DISCOUNT=0.85`, `MIN_TOPIC_ENTRIES=2`, `MAX_TOPIC_ENTRIES=6`,
`MIN_TOPIC_SCORE=80`, `TRIAGE_DEEP_THRESHOLD=55`, `MAX_DEEP_EVALUATIONS=30`.
`freshness_factor(published_at, discovered_at, now)`, `triage_score(payload)`, `score_essay(essay, payload, now) -> dict {essay, evaluation, score, freshness_factor, primary_topic, explanation}`,
`build_top_ranking(scored, previous_positions: dict[str,int] | None) -> list[entry]` (entry = scored + `position, previous_position, movement`).
Python `round()` es de banquero: usar `math.floor(x + 0.5)` para igualar `Math.round`.

### `reading_rules.py` (Strategy)
Una clase por acción con `name`, `allowed_from: frozenset`, `next_status`, `preference_delta`, `removes_from_ranking: bool`:

| Acción | Desde | Hacia | Δ preferencia | Sale del Top |
| --- | --- | --- | --- | --- |
| `started_reading` | ranked | reading | 0 | no |
| `marked_read` | ranked, reading | read | +3 | sí |
| `dismissed` | candidate, ranked, reading | dismissed | −2 | sí |
| `restored` | dismissed | candidate | 0 | no (vuelve a la reserva) |

`ACTIONS` registro; `action_for(name)` (desconocida → `BusinessRuleError`); `check(current_status)` lanza
`BusinessRuleError("La transición de lectura no es válida.")`. `RATING_DELTAS = {1:-4, 2:-2, 3:0, 4:2, 5:4}`.
`adjust_interest(interest: dict, delta) -> dict` (ajuste aprendido en [−20, 20], efectivo = base + ajuste en [50, 150]).

### `processing.py`
`ALLOWED_TAGS` (los `MOCK_ALLOWED_TAGS` del TS), `slugify(value, max_len=90)`, `build_mock_draft(essay: dict, read_at: str) -> dict`
(payload con title, author, publication, source_url, published_at, read_at, thesis, summary, connections (≥2, tipos `[CONEXIÓN]|[TENSIÓN]|[EXTENSIÓN]`),
tags (≥2, de ALLOWED_TAGS), srs_cards (≥1), study_route), `validate_draft(payload) -> list[str]`, `target_path_for(payload) -> str`
(`raw/articles/<slug autor-título-año>.md`), `render_markdown(payload) -> str` (frontmatter YAML a mano + secciones).

## Datos (MongoDB) y repositorios

Colecciones: `sources`, `essays`, `ingestion_runs`, `ranking_runs`, `ranking_snapshots`, `decisions`, `interests`, `drafts`, `users`.
Cada repo recibe la colección en el constructor, tiene `ensure_indexes()` y SOLO guarda/lee (sin reglas).

- `SourcesRepo`: índice único `feed_url`. `list(include_archived=False)`, `get(id)`, `find_by_feed_url(url)`, `create(doc)`, `update(id, fields) -> doc|None`, `list_active(ids=None)`.
- `EssaysRepo`: índice único `canonical_url`. `insert_new(docs) -> (created, duplicates)` (duplicado por `canonical_url` o `fingerprint`), `get(id)`, `list_by_status(statuses)`, `candidates(limit=500)` (status candidate|ranked, por `published_at` desc), `set_status(id, expected: list, new) -> doc|None` (atómico), `set_many_status(ids, new)`.
- `RunsRepo` (ingesta): `create(doc)`, `update(id, fields)`, `recent(limit)`.
- `RankingRepo`: `create_run(doc)`, `update_run(id, fields)`, `recent_runs(limit)`, `save_snapshot(doc)`, `latest_snapshot()`, `replace_snapshot_entries(id, entries, reserve)`.
- `DecisionsRepo`: `add(doc)`, `last_with_topic(essay_id)`, `by_essay(essay_id)`.
- `InterestsRepo`: índice único `slug`. `list(active_only=False)`, `get(id)`, `find_by_name(name)`, `upsert(doc)`, `update(id, fields)`.
- `DraftsRepo`: índice único `essay_id`. `get(essay_id)`, `save(doc)`, `finalize(essay_id, fields) -> doc|None` (solo si status draft, atómico).

`tests/fakes.py` implementa los mismos métodos en memoria (puertos y adaptadores).

## Servicios (las reglas viven aquí)

- `SourcesService(sources, essays, runs, feed_client, clock)`:
  `list_sources()`, `get_source(id)`, `create_source(data: dict)` (canonicaliza `feed_url`; inválida → `BusinessRuleError("La URL del feed no es válida.")`;
  repetida → `BusinessRuleError("Ya existe una fuente con esa URL.")`), `update_source(id, data)`, `set_status(id, "active"|"paused")`,
  `archive_source(id)` (archivada = no existe para la API → 404 la segunda vez), `run_ingestion(source_ids=None, processed_wiki_urls=())`
  (sin activas → `BusinessRuleError("No hay fuentes activas para sincronizar.")`; por fuente: ok/not_modified/failed con error saneado sin URLs;
  guarda ensayos `status="candidate"` con `source_id, source_name, source_topics, discovered_at`; run con contadores y estado completed/partial/failed),
  `list_runs(limit=10)`.
- `RankingService(essays, ranking, interests, provider, clock)`: `run_ranking()` (prefiltro → triaje → profundo → `build_top_ranking` con posiciones previas;
  guarda snapshot `{id, day_key, threshold, entries, reserve, created_at}`, `reserve` = puntuados ≥ umbral que no entraron, ordenados;
  los del Top pasan a `ranked`, los `ranked` que salieron vuelven a `candidate`; sin candidatos → `BusinessRuleError("No hay ensayos candidatos para evaluar.")`),
  `current_ranking()` (sin snapshot → `NotFoundError("Todavía no hay un ranking: ejecuta POST /ranking/runs.")`), `list_runs(limit=10)`.
- `ReadingService(essays, ranking, decisions, interests, clock)`: `transition(essay_id, action) -> {essay_id, status, replacement_title}`
  (Strategy; registra decisión con tema/posición/puntaje; ajusta interés del tema; si sale del Top, quita la entrada del snapshot y sube la primera
  de la reserva cuyo ensayo siga `candidate` → `ranked`, renumerando; `restored` devuelve la entrada quitada a la reserva),
  `rate(essay_id, rating, note)` (solo `read`, si no `BusinessRuleError("Solo se puede valorar un ensayo leído.")`), `dashboard()`
  `{reading, history, dismissed, totals}`, `list_interests()`, `save_interest(data)` (slug único; peso base 50–150), `set_interest_status(id, status)`,
  `ensure_default_interests()` (las 6 temáticas, peso 100).
- `ProcessingService(essays, drafts, decisions, clock)`: `create_draft(essay_id)` (solo `read`: `BusinessRuleError("Solo un ensayo confirmado como leído puede procesarse.")`;
  finalizado → `BusinessRuleError("El raw ya fue finalizado y no puede regenerarse.")`), `get_draft(essay_id)`, `finalize(essay_id)`
  (sin borrador → `BusinessRuleError("Primero genera el borrador.")`; validación con errores → 409 con los errores; devuelve `{target_path, markdown, finalized_at}`).

## HTTP (`main.py`) — rutas delgadas

Roles: `owner` (todo) y `guest` (solo lectura: cualquier POST/PATCH/DELETE autenticado → 403 «Tu rol solo puede consultar»).

| Método | Ruta | Auth | Servicio |
| --- | --- | --- | --- |
| GET | `/health` | no | — |
| POST | `/token` | no | login (form OAuth2) |
| GET | `/ranking` | no | `current_ranking` (el Top 20 público, como `/preparations`) |
| GET | `/sources` | no | `list_sources` |
| POST | `/sources` | owner | `create_source` → 201 / 409 duplicada |
| GET/PATCH/DELETE | `/sources/{id}` | sí / owner / owner | get / update / archive (204) |
| POST | `/sources/{id}/pause`, `/sources/{id}/activate` | owner | set_status |
| POST | `/ingestion/runs` | owner | `run_ingestion` → 201 |
| GET | `/ingestion/runs` | sí | list_runs |
| POST | `/ranking/runs` | owner | `run_ranking` → 201 |
| GET | `/ranking/runs` | sí | list_runs |
| POST | `/essays/{id}/transitions` `{action}` | owner | transition (200 / 409) |
| POST | `/essays/{id}/rating` `{rating 1-5, note}` | owner | rate (204 / 409) |
| GET | `/reading` | sí | dashboard |
| GET/POST | `/interests` | sí / owner | list / save |
| POST | `/essays/{id}/draft` | owner | create_draft → 201 / 409 |
| GET | `/essays/{id}/draft` | sí | get_draft |
| POST | `/essays/{id}/draft/finalize` | owner | finalize |

`FEED_MODE=fixture` (por defecto en pruebas) usa `FixtureFeedClient` con `data/fixture_feeds/*.xml`; `FEED_MODE=http` (por defecto en producción) usa feeds reales.
503 si MongoDB no está disponible (ya implementado). `/docs` queda activo.

**Criterio 2 del profesor, adaptado:** `POST /token` → `POST /sources` (201) → la misma URL otra vez (409 «Ya existe una fuente con esa URL.») →
`DELETE /sources/{id}` (204). Y la regla editorial: transición inválida o borrador de un ensayo no leído → 409.
