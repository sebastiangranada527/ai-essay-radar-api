"""Utilidades de texto, URL y fechas del dominio. Todo es puro: sin red, sin Mongo, sin HTTP.

Port de lib/url.ts y lib/feed-text.ts. Las mismas reglas se aplican siempre que entra texto de un feed,
porque un feed no es confiable: puede traer marcado, entidades rotas o puntos de código imposibles."""
import hashlib
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit, urlunsplit

MAX_TEXT_LENGTH = 2000
MAX_CODE_POINT = 0x10FFFF
BOGOTA_OFFSET = timedelta(hours=-5)  # Bogotá no tiene horario de verano: UTC-5 fijo
_TRACKING_PARAMETERS = {"fbclid", "gclid", "mc_cid", "mc_eid"}
_DEFAULT_PORTS = {"http": 80, "https": 443}


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def to_iso(value: datetime) -> str:
    """ISO 8601 UTC con milisegundos y «Z», igual que `Date.toISOString()`."""
    utc = value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"


def parse_datetime(value: str | None) -> datetime | None:
    """Lee ISO 8601 o RFC 822 (lo que publican los feeds). Sin zona se asume UTC; ilegible → None."""
    if not value or not value.strip():
        return None
    raw = value.strip()
    parsed: datetime | None
    try:
        parsed = datetime.fromisoformat(raw)
    except ValueError:
        try:
            parsed = parsedate_to_datetime(raw)
        except (TypeError, ValueError, IndexError):
            return None
    if parsed is None:
        return None
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


def bogota_day(value: datetime) -> str:
    """Día del radar (YYYY-MM-DD) en hora de Bogotá."""
    utc = value.astimezone(timezone.utc) if value.tzinfo else value.replace(tzinfo=timezone.utc)
    return (utc + BOGOTA_OFFSET).strftime("%Y-%m-%d")


def _is_tracking(key: str) -> bool:
    lowered = key.lower()
    return lowered.startswith("utm_") or lowered in _TRACKING_PARAMETERS


def canonicalize_http_url(value: str) -> str | None:
    """URL canónica para deduplicar: solo http(s), sin fragmento ni parámetros de seguimiento."""
    try:
        parts = urlsplit(value.strip())
        host = parts.hostname
        port = parts.port
    except ValueError:
        return None
    if parts.scheme not in ("http", "https") or not host:
        return None
    query = "&".join(pair for pair in parts.query.split("&") if pair and not _is_tracking(pair.split("=", 1)[0]))
    path = parts.path or "/"
    if len(path) > 1:
        path = path.rstrip("/") or "/"
    netloc = host if ":" not in host else f"[{host}]"
    if port and port != _DEFAULT_PORTS[parts.scheme]:
        netloc += f":{port}"
    if parts.username:
        userinfo = parts.username + (f":{parts.password}" if parts.password else "")
        netloc = f"{userinfo}@{netloc}"
    return urlunsplit((parts.scheme, netloc, path, query, ""))


def _decode_code_point(match: str, code: int) -> str:
    """Un feed puede declarar un punto de código imposible; devolver el original evita anular la fuente entera."""
    if code < 0 or code > MAX_CODE_POINT or 0xD800 <= code <= 0xDFFF:
        return match
    return chr(code)


def sanitize_feed_text(value: str | None) -> str | None:
    """Quita marcado y resuelve entidades HTML (máx. 2000 caracteres).

    No es idempotente respecto de `&lt;`/`&gt;`: se resuelven después de quitar etiquetas, así que
    `&lt;script&gt;` sobrevive como texto `<script>` y una segunda pasada lo eliminaría."""
    if not value:
        return None
    text = re.sub(r"<script[\s\S]*?</script>", " ", value, flags=re.I)
    text = re.sub(r"<style[\s\S]*?</style>", " ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"&(nbsp|#160);", " ", text, flags=re.I)
    text = re.sub(r"&(amp|#38);", "&", text, flags=re.I)
    text = re.sub(r"&(quot|#34);", '"', text, flags=re.I)
    text = re.sub(r"&(apos|#39);", "'", text, flags=re.I)
    text = re.sub(r"&lt;", "<", text, flags=re.I)
    text = re.sub(r"&gt;", ">", text, flags=re.I)
    text = re.sub(r"&#(\d+);", lambda m: _decode_code_point(m.group(0), int(m.group(1))), text)
    text = re.sub(r"&#x([\da-f]+);", lambda m: _decode_code_point(m.group(0), int(m.group(1), 16)), text, flags=re.I)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:MAX_TEXT_LENGTH] if text else None


# Varios WordPress cierran cada entrada con «The post <título> appeared first on <revista>.»: repite el título y no
# dice nada del contenido. El tramo del título se acota por longitud (hay títulos con punto), el de la revista, por punto.
_FEED_BOILERPLATE = re.compile(r"\s*the post\b[\s\S]{0,300}?\bappeared first on\b[^.]{0,80}\.\s*$", re.I)


def strip_feed_boilerplate(value: str | None) -> str | None:
    if not value:
        return None
    stripped = _FEED_BOILERPLATE.sub("", value).strip()
    return stripped or None


def _normalize_for_fingerprint(value: str | None) -> str:
    text = unicodedata.normalize("NFKD", value or "")
    text = re.sub(r"[̀-ͯ]", "", text).lower()
    return re.sub(r"[\W_]+", " ", text).strip()


def essay_fingerprint(title: str, author: str | None, published_at: str | None) -> str:
    """Huella para detectar el mismo ensayo bajo otra URL: título, autor y día de publicación normalizados."""
    day = published_at[:10] if published_at else ""
    joined = "|".join([_normalize_for_fingerprint(title), _normalize_for_fingerprint(author), day])
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def slugify(value: str, max_len: int = 90) -> str:
    """Minúsculas ASCII separadas por guiones; sin diacríticos."""
    text = unicodedata.normalize("NFD", value)
    text = re.sub(r"[̀-ͯ]", "", text).lower()
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")[:max_len]
