"""Borrador simulado de un ensayo leído, su validación y su render a markdown (processing/policy.ts y render.ts).

El borrador del port es completo y válido desde el inicio (a diferencia del original, que lo dejaba con marcadores
para que una persona lo editara): aquí no hay editor, así que `finalize` debe poder cerrar lo que `create_draft` abre."""
import hashlib
import json
import re

from text import slugify

ALLOWED_TAGS = [
    "ai-ethics", "ai-policy", "critical-thinking", "data-engineering", "epistemology",
    "historia", "llm", "philosophy", "pensamiento-politico", "social-sciences",
]
INDEX_PAGES = [
    "ai-ethics", "data-governance", "frecuencia-no-es-verdad", "paradigma-imitacion-ia",
    "pensamiento-critico", "sesgo-algoritmico", "suspender-el-cielo",
]
CONNECTION_TYPES = ("[CONEXIÓN]", "[TENSIÓN]", "[EXTENSIÓN]")
_REQUIRED_TEXT = ("title", "author", "publication", "source_url", "read_at", "thesis", "summary", "study_route")


def build_mock_draft(essay: dict, read_at: str) -> dict:
    """Borrador determinista a partir de los metadatos del ensayo; `read_at` es el día de lectura (YYYY-MM-DD)."""
    title = essay["title"]
    summary = essay.get("summary") or f"Resumen pendiente de «{title}»: el feed no trajo texto suficiente."
    return {
        "title": title,
        "author": essay.get("author") or "Autor por confirmar",
        "publication": essay["source_name"],
        "source_url": essay["canonical_url"],
        "published_at": essay.get("published_at") or "",
        "read_at": read_at,
        "thesis": f"Idea central de «{title}», por formular con tus palabras tras la lectura.",
        "summary": summary,
        "connections": [
            {"entity": INDEX_PAGES[0], "type": "[CONEXIÓN]", "notes": "Comparte el marco ético del ensayo."},
            {"entity": INDEX_PAGES[4], "type": "[TENSIÓN]", "notes": "Pone a prueba una premisa del pensamiento crítico."},
        ],
        "tags": ["philosophy", "critical-thinking"],
        "srs_cards": [{"question": f"¿Cuál es la tesis de «{title}»?", "answer": "La tesis central del ensayo."}],
        "study_route": "Releer la tesis, contrastarla con las conexiones y repasar las tarjetas SRS en una semana.",
        "processing_note": "Borrador simulado generado por el radar.",
    }


def _blank(value) -> bool:
    return not isinstance(value, str) or not value.strip()


def _validate_connections(payload: dict) -> list[str]:
    connections = payload.get("connections") or []
    errors = []
    if len(connections) < 2:
        errors.append("connections: se requieren al menos 2 conexiones.")
    if any(c.get("type") not in CONNECTION_TYPES for c in connections):
        errors.append("connections: el tipo debe ser [CONEXIÓN], [TENSIÓN] o [EXTENSIÓN].")
    if any(_blank(c.get("notes")) for c in connections):
        errors.append("connections: cada conexión necesita notas.")
    unknown = [c.get("entity") for c in connections if c.get("entity") not in INDEX_PAGES]
    if unknown:
        errors.append(f"Conexiones ausentes de index.md: {', '.join(map(str, unknown))}.")
    return errors


def validate_draft(payload: dict) -> list[str]:
    """Errores legibles; lista vacía = se puede finalizar."""
    errors = [f"{field}: no puede estar vacío." for field in _REQUIRED_TEXT if _blank(payload.get(field))]
    if not _blank(payload.get("source_url")) and not re.match(r"^https?://", payload["source_url"]):
        errors.append("source_url: debe ser una URL http o https.")
    tags = payload.get("tags") or []
    if len(tags) < 2:
        errors.append("tags: se requieren al menos 2 etiquetas.")
    invalid_tags = [t for t in tags if t not in ALLOWED_TAGS]
    if invalid_tags:
        errors.append(f"Tags fuera de SCHEMA.md: {', '.join(invalid_tags)}.")
    cards = payload.get("srs_cards") or []
    if not cards or any(_blank(c.get("question")) or _blank(c.get("answer")) for c in cards):
        errors.append("srs_cards: se requiere al menos una tarjeta con pregunta y respuesta.")
    errors.extend(_validate_connections(payload))
    return list(dict.fromkeys(errors))


def target_path_for(payload: dict) -> str:
    """`raw/articles/<apellido-título-año>.md`; sin año de publicación, «sin-fecha»."""
    words = payload["author"].split()
    author = words[-1] if words else payload["author"]
    match = re.match(r"^\d{4}", payload.get("published_at") or "")
    year = match.group(0) if match else "sin-fecha"
    slug = slugify("-".join([author, payload["title"], year]))
    return f"raw/articles/{slug}.md"


def _yaml(value: str | None) -> str:
    """Texto como escalar YAML entre comillas dobles: JSON es YAML válido y escapa todo lo peligroso."""
    return json.dumps(value if value is not None else "", ensure_ascii=False)


def _frontmatter(payload: dict, sha256: str, ingested: str) -> str:
    lines = [
        "tipo: ensayo",
        f"titulo: {_yaml(payload['title'])}",
        f"autor: {_yaml(payload['author'])}",
        f"obra: {_yaml(payload['publication'])}",
        f"url: {_yaml(payload['source_url'])}",
        f"fecha_publicacion: {_yaml(payload.get('published_at')) if payload.get('published_at') else 'null'}",
        f"fecha_lectura: {_yaml(payload['read_at'])}",
        f"tesis_desnuda: {_yaml(payload['thesis'])}",
        f"resumen: {_yaml(payload['summary'])}",
        "conexiones:",
        *[f"  - entidad: {_yaml(c['entity'])}\n    tipo: {_yaml(c['type'])}\n    notas: {_yaml(c['notes'])}"
          for c in payload["connections"]],
        "tags:",
        *[f"  - {_yaml(tag)}" for tag in payload["tags"]],
        "estado: leido",
        f"note: {_yaml(payload.get('processing_note'))}",
        f"ingested: {_yaml(ingested)}",
        f"sha256: {sha256}",
    ]
    return "\n".join(lines)


def render_body(payload: dict) -> str:
    connections = "\n".join(f"- [[{c['entity']}]] — {c['type']} {c['notes']}" for c in payload["connections"])
    srs = "\n".join(f"- **P:** {c['question']} → **R:** {c['answer']}" for c in payload["srs_cards"])
    return (
        f"# {payload['title']}\n\n"
        f"Ensayo de **{payload['author']}** (*{payload['publication']}*). Ver frontmatter para metadatos completos.\n\n"
        f"## Tesis desnuda\n\n{payload['thesis']}\n\n"
        f"## Resumen\n\n{payload['summary']}\n\n"
        f"## Conexiones\n\n{connections}\n\n"
        f"## Tarjetas SRS\n\n{srs}\n\n"
        f"## Ruta de estudio\n\n{payload['study_route']}\n\n"
        f"## Nota de procesamiento\n\n{payload.get('processing_note') or 'Borrador revisado manualmente.'}\n"
    )


def render_markdown(payload: dict, ingested: str | None = None) -> str:
    """Frontmatter YAML escrito a mano (sin dependencia) + cuerpo; el sha256 es el del cuerpo, para detectar ediciones.
    `ingested` es el día (YYYY-MM-DD) en que se finaliza; por defecto, el de lectura."""
    body = render_body(payload)
    sha256 = hashlib.sha256(body.encode("utf-8")).hexdigest()
    return f"---\n{_frontmatter(payload, sha256, ingested or payload['read_at'])}\n---\n{body}"
