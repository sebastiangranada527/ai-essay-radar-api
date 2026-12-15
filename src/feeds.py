"""Leer feeds: parsear RSS 2.0, RDF y Atom, y descargarlos por HTTP (o desde ejemplos locales en pruebas/demo).

Port de sources/parser.ts y fetcher.ts. Los espacios de nombres se ignoran (`dc:creator`, `content:encoded`),
así un mismo código cubre las tres variantes. El HTTP usa solo la biblioteca estándar."""
import ipaddress
import json
import socket
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlsplit

from text import canonicalize_http_url, essay_fingerprint, parse_datetime, sanitize_feed_text, strip_feed_boilerplate, to_iso

MAX_FEED_BYTES = 5_000_000
REQUEST_TIMEOUT_SECONDS = 15
USER_AGENT = "EssayRadar/1.0"
MAX_REDIRECTS = 5
ACCEPT = "application/atom+xml, application/rss+xml, application/xml, text/xml;q=0.9"

INVALID_XML = "El feed no contiene XML válido."
UNKNOWN_FORMAT = "El documento no es un feed RSS o Atom reconocido."


def _local(tag) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _child(parent: ET.Element, *names: str) -> ET.Element | None:
    """Primer hijo cuyo nombre local esté en `names`, en el orden de preferencia de `names`."""
    for name in names:
        for child in parent:
            if _local(child.tag) == name:
                return child
    return None


def _text(element: ET.Element | None) -> str | None:
    if element is None:
        return None
    return "".join(element.itertext()).strip() or None


def _first_text(parent: ET.Element, *names: str) -> str | None:
    """`a ?? b ?? c` del original: el primer hijo de esos nombres que traiga texto."""
    for name in names:
        for child in parent:
            if _local(child.tag) == name and (value := _text(child)):
                return value
    return None


def _atom_link(entry: ET.Element) -> str | None:
    links = [c for c in entry if _local(c.tag) == "link"]
    preferred = next((c for c in links if c.get("rel") in (None, "alternate")), links[0] if links else None)
    if preferred is None:
        return None
    return (preferred.get("href") or "").strip() or _text(preferred)


def _rss_link(item: ET.Element) -> str | None:
    """En RSS el enlace es texto; un `atom:link` con href del mismo nombre local no cuenta."""
    for child in item:
        if _local(child.tag) == "link" and child.get("href") is None and (value := _text(child)):
            return value
    return None


def _author(item: ET.Element) -> str | None:
    author = _child(item, "author")
    if author is not None and (name := _child(author, "name")) is not None:
        return sanitize_feed_text(_text(name))
    return sanitize_feed_text(_first_text(item, "creator", "author"))


def _published_at(item: ET.Element) -> str | None:
    parsed = parse_datetime(_first_text(item, "published", "updated", "pubDate", "date"))
    return to_iso(parsed) if parsed else None


def _parse_item(item: ET.Element, language: str, atom: bool) -> dict | None:
    title = sanitize_feed_text(_text(_child(item, "title")))
    raw_url = _atom_link(item) if atom else _rss_link(item)
    canonical_url = canonicalize_http_url(raw_url) if raw_url else None
    if not title or not canonical_url:
        return None
    author = _author(item)
    published_at = _published_at(item)
    summary = strip_feed_boilerplate(sanitize_feed_text(_first_text(item, "summary", "description", "encoded", "content")))
    return {
        "canonical_url": canonical_url,
        "guid": _first_text(item, "guid", "id"),
        "fingerprint": essay_fingerprint(title, author, published_at),
        "title": title,
        "author": author,
        "language": language,
        "published_at": published_at,
        "summary": summary,
    }


def _parse_root(xml: str) -> ET.Element:
    # Una entidad declarada en el DOCTYPE permite expandir XML hasta agotar la memoria: un feed no la necesita.
    if "<!ENTITY" in xml:
        raise ValueError(INVALID_XML)
    try:
        return ET.fromstring(xml)
    except ET.ParseError:
        raise ValueError(INVALID_XML) from None


def parse_feed(xml: str, language: str) -> list[dict]:
    """Candidatos del feed, sin repetir `canonical_url`. Los ítems sin título o sin URL válida se omiten."""
    root = _parse_root(xml)
    kind = _local(root.tag)
    if kind not in ("rss", "RDF", "feed"):
        raise ValueError(UNKNOWN_FORMAT)
    atom = kind == "feed"
    items = [e for e in root.iter() if _local(e.tag) == ("entry" if atom else "item")]
    unique: dict[str, dict] = {}
    for item in items:
        candidate = _parse_item(item, language, atom)
        if candidate and candidate["canonical_url"] not in unique:
            unique[candidate["canonical_url"]] = candidate
    return list(unique.values())


def _assert_public_http_url(url: str) -> None:
    """Rechaza esquemas ajenos y hosts privados: una fuente no debe servir para sondear la red interna."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise RuntimeError("La URL de la fuente no es válida.")
    try:
        addresses = {info[4][0] for info in socket.getaddrinfo(parts.hostname, parts.port or 443)}
    except socket.gaierror:
        raise RuntimeError("No fue posible resolver el dominio de la fuente.") from None
    if any(not ipaddress.ip_address(a).is_global for a in addresses):
        raise RuntimeError("La fuente apunta a una dirección no pública.")


class _GuardedRedirects(urllib.request.HTTPRedirectHandler):
    max_redirections = MAX_REDIRECTS

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _assert_public_http_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class HttpFeedClient:
    """Descarga un feed con ETag/Last-Modified (304 → `not_modified`), tiempo y tamaño acotados."""

    def fetch(self, source: dict) -> dict:
        _assert_public_http_url(source["feed_url"])
        request = urllib.request.Request(source["feed_url"], headers={"Accept": ACCEPT, "User-Agent": USER_AGENT})
        if source.get("etag"):
            request.add_header("If-None-Match", source["etag"])
        if source.get("last_modified"):
            request.add_header("If-Modified-Since", source["last_modified"])
        opener = urllib.request.build_opener(_GuardedRedirects)
        try:
            with opener.open(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
                body = response.read(MAX_FEED_BYTES + 1)
                if len(body) > MAX_FEED_BYTES:
                    raise RuntimeError("El feed excede el tamaño máximo permitido.")
                return {
                    "status": "ok",
                    "http_status": response.status,
                    "etag": response.headers.get("ETag"),
                    "last_modified": response.headers.get("Last-Modified"),
                    "candidates": parse_feed(body.decode("utf-8", errors="replace"), source["language"]),
                }
        except urllib.error.HTTPError as error:
            if error.code == 304:
                return {
                    "status": "not_modified",
                    "http_status": 304,
                    "etag": error.headers.get("ETag") or source.get("etag"),
                    "last_modified": error.headers.get("Last-Modified") or source.get("last_modified"),
                    "candidates": [],
                }
            raise RuntimeError(f"La fuente respondió HTTP {error.code}.") from None
        except urllib.error.URLError:
            raise RuntimeError("No fue posible descargar la fuente.") from None


class FixtureFeedClient:
    """Mismo contrato que `HttpFeedClient`, pero lee XML ya cargado: pruebas y demo sin red."""

    def __init__(self, feeds: dict[str, str]):
        # Las fuentes guardan la URL canónica (sin «/» final), así que las claves se canonicalizan igual para coincidir.
        self.feeds = {canonicalize_http_url(url) or url: xml for url, xml in feeds.items()}

    @classmethod
    def from_directory(cls, directory: str | Path) -> "FixtureFeedClient":
        """Carga `index.json` (feed_url → nombre de archivo) y los XML que referencia."""
        base = Path(directory)
        index = json.loads((base / "index.json").read_text(encoding="utf-8"))
        return cls({url: (base / name).read_text(encoding="utf-8") for url, name in index.items()})

    def fetch(self, source: dict) -> dict:
        xml = self.feeds.get(canonicalize_http_url(source["feed_url"]) or source["feed_url"])
        if xml is None:
            raise RuntimeError("No hay un feed de ejemplo para esa fuente.")
        return {"status": "ok", "http_status": 200, "etag": None, "last_modified": None,
                "candidates": parse_feed(xml, source["language"])}
