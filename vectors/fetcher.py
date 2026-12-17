"""Descarga el texto de un ensayo desde su página y lo parte en fragmentos.

Buen visitante: User-Agent identificable, respeta robots.txt, límite de tamaño y de tiempo, y no sigue
a direcciones internas (misma idea que la guarda SSRF de src/feeds.py). Nunca se guarda el texto completo:
quien llama solo conserva vectores y extractos cortos.
"""
import ipaddress
import socket
import urllib.request
import urllib.robotparser
from urllib.parse import urlparse

USER_AGENT = "RadarDeEnsayos/0.1 (proyecto academico; lectura personal)"
MAX_BYTES = 2_000_000
TIMEOUT = 10
CHUNK_WORDS = 250
MIN_FULL_WORDS = 600  # menos que esto suele ser un muro de pago o un extracto

FULL, PARTIAL, SUMMARY_ONLY = "completo", "parcial", "solo_resumen"


def _public_host(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return False
    return True


def _allowed_by_robots(url: str) -> bool:
    parts = urlparse(url)
    rp = urllib.robotparser.RobotFileParser()
    try:
        req = urllib.request.Request(f"{parts.scheme}://{parts.netloc}/robots.txt", headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            rp.parse(r.read(200_000).decode("utf-8", "ignore").splitlines())
    except Exception:
        return True  # sin robots.txt legible se asume permitido
    return rp.can_fetch(USER_AGENT, url)


def download_html(url: str) -> str | None:
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname or not _public_host(parts.hostname):
        return None
    if not _allowed_by_robots(url):
        return None
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            if "html" not in r.headers.get("Content-Type", ""):
                return None
            return r.read(MAX_BYTES).decode("utf-8", "ignore")
    except Exception:
        return None


def extract_text(html: str) -> str:
    import trafilatura
    return trafilatura.extract(html, include_comments=False, include_tables=False) or ""


def chunk(text: str, size: int = CHUNK_WORDS) -> list[str]:
    words = text.split()
    pieces = [words[i:i + size] for i in range(0, len(words), size)]
    if len(pieces) > 1 and len(pieces[-1]) < size // 4:  # un final muy corto se une al anterior
        tail = pieces.pop()
        pieces[-1] += tail
    return [" ".join(p) for p in pieces]


def fetch_essay_text(url: str, download=download_html) -> tuple[str, str]:
    """Devuelve (texto, estado). Si no se puede leer, texto vacío y estado solo_resumen."""
    html = download(url)
    text = extract_text(html) if html else ""
    n = len(text.split())
    if n == 0:
        return "", SUMMARY_ONLY
    return text, FULL if n >= MIN_FULL_WORDS else PARTIAL
