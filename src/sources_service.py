"""Reglas de las fuentes y de la ingesta (ingest.ts + el repositorio de fuentes): validar URL, evitar duplicados,
sincronizar por fuente sin que una caída tumbe a las demás y registrar qué pasó en cada una."""
import re
import time
import uuid
from collections.abc import Callable
from datetime import datetime

from catalog import INITIAL_SOURCE_CATALOG
from errors import BusinessRuleError, NotFoundError
from text import canonicalize_http_url, to_iso, utc_now

INVALID_URL = "La URL del feed no es válida."
DUPLICATE_URL = "Ya existe una fuente con esa URL."
NO_ACTIVE = "No hay fuentes activas para sincronizar."
NOT_FOUND = "La fuente no existe."
EDITABLE_FIELDS = ("name", "language", "topics")


def safe_error(error: Exception) -> str:
    """Mensaje apto para guardar y mostrar: sin URLs (pueden llevar tokens) y acotado."""
    message = str(error) or "Error desconocido."
    return re.sub(r"https?://\S+", "[URL]", message)[:500]


class SourcesService:
    def __init__(self, sources, essays, runs, feed_client, clock: Callable[[], datetime] = utc_now):
        self.sources = sources
        self.essays = essays
        self.runs = runs
        self.feed_client = feed_client
        self.clock = clock

    def _now(self) -> str:
        return to_iso(self.clock())

    def _live(self, source_id: str) -> dict:
        """Una fuente archivada no existe para la API."""
        source = self.sources.get(source_id)
        if source is None or source["status"] == "archived":
            raise NotFoundError(NOT_FOUND)
        return source

    def list_sources(self) -> list[dict]:
        return self.sources.list()

    def get_source(self, source_id: str) -> dict:
        return self._live(source_id)

    def create_source(self, data: dict) -> dict:
        feed_url = canonicalize_http_url(data.get("feed_url") or "")
        if feed_url is None:
            raise BusinessRuleError(INVALID_URL)
        now = self._now()
        fields = {"name": data["name"].strip(), "language": data.get("language", "en"), "topics": list(data.get("topics") or [])}
        existing = self.sources.find_by_feed_url(feed_url)
        if existing and existing["status"] != "archived":
            raise BusinessRuleError(DUPLICATE_URL)
        if existing:  # archivada: la URL sigue reservada por el índice único, así que se reactiva en vez de duplicarse
            return self.sources.update(existing["id"], {**fields, "status": "active", "last_error": None, "updated_at": now})
        source = {
            "id": uuid.uuid4().hex, **fields, "feed_url": feed_url, "status": "active", "etag": None, "last_modified": None,
            "last_fetched_at": None, "last_successful_at": None, "last_error": None, "created_at": now, "updated_at": now,
        }
        return self.sources.create(source)

    def update_source(self, source_id: str, data: dict) -> dict:
        self._live(source_id)
        fields = {key: data[key] for key in EDITABLE_FIELDS if data.get(key) is not None}
        if data.get("feed_url") is not None:
            feed_url = canonicalize_http_url(data["feed_url"])
            if feed_url is None:
                raise BusinessRuleError(INVALID_URL)
            other = self.sources.find_by_feed_url(feed_url)
            if other and other["id"] != source_id:
                raise BusinessRuleError(DUPLICATE_URL)
            fields.update(feed_url=feed_url, etag=None, last_modified=None)  # otro feed: los validadores del anterior no sirven
        return self.sources.update(source_id, {**fields, "updated_at": self._now()})

    def set_status(self, source_id: str, status: str) -> dict:
        if status not in ("active", "paused"):
            raise BusinessRuleError("El estado debe ser active o paused.")
        self._live(source_id)
        fields = {"status": status, "updated_at": self._now()}
        if status == "active":
            fields["last_error"] = None
        return self.sources.update(source_id, fields)

    def archive_source(self, source_id: str) -> None:
        self._live(source_id)
        self.sources.update(source_id, {"status": "archived", "updated_at": self._now()})

    def list_runs(self, limit: int = 10) -> list[dict]:
        return self.runs.recent(limit)

    def seed_catalog(self) -> int:
        """Carga las fuentes iniciales que falten; devuelve cuántas creó."""
        created = 0
        for item in INITIAL_SOURCE_CATALOG:
            if self.sources.find_by_feed_url(canonicalize_http_url(item["feed_url"])) is None:
                self.create_source(item)
                created += 1
        return created

    def run_ingestion(self, source_ids: list[str] | None = None, processed_wiki_urls=()) -> dict:
        sources = self.sources.list_active(source_ids)
        if not sources:
            raise BusinessRuleError(NO_ACTIVE)
        run = self.runs.create({
            "id": uuid.uuid4().hex, "status": "running", "sources_attempted": len(sources), "sources_succeeded": 0,
            "sources_failed": 0, "items_found": 0, "essays_created": 0, "duplicates": 0, "excluded_by_wiki": 0,
            "fetches": [], "started_at": self._now(), "completed_at": None,
        })
        excluded_urls = {u for u in (canonicalize_http_url(url) for url in processed_wiki_urls) if u}
        for source in sources:
            self._ingest_source(run, source, excluded_urls)
        run["status"] = self._final_status(run)
        run["completed_at"] = self._now()
        self.runs.update(run["id"], run)
        return run

    @staticmethod
    def _final_status(run: dict) -> str:
        if run["sources_succeeded"] == 0:
            return "failed"
        return "partial" if run["sources_failed"] else "completed"

    def _ingest_source(self, run: dict, source: dict, excluded_urls: set[str]) -> None:
        """Una fuente que falla se registra y se sigue con las demás: la ingesta es parcial, no todo-o-nada."""
        started = time.monotonic()
        started_at = self._now()
        fetch = {"source_id": source["id"], "source_name": source["name"], "status": "completed", "http_status": None,
                 "items_found": 0, "essays_created": 0, "duplicates": 0, "excluded_by_wiki": 0, "error_message": None,
                 "started_at": started_at}
        try:
            result = self.feed_client.fetch(source)
            fetch["http_status"] = result["http_status"]
            if result["status"] == "not_modified":
                fetch["status"] = "not_modified"
            else:
                self._store_candidates(source, result["candidates"], excluded_urls, fetch)
            self.sources.update(source["id"], {
                "status": "active", "etag": result.get("etag"), "last_modified": result.get("last_modified"),
                "last_fetched_at": self._now(), "last_successful_at": self._now(), "last_error": None})
            run["sources_succeeded"] += 1
        except Exception as error:  # noqa: BLE001 - cualquier fallo de una fuente (red, XML, HTTP) es un resultado, no un crash
            fetch.update(status="failed", error_message=safe_error(error))
            self.sources.update(source["id"], {"status": "error", "last_fetched_at": self._now(), "last_error": fetch["error_message"]})
            run["sources_failed"] += 1
        fetch["duration_ms"] = int((time.monotonic() - started) * 1000)
        run["fetches"].append(fetch)
        for key in ("items_found", "essays_created", "duplicates", "excluded_by_wiki"):
            run[key] += fetch[key]

    def _store_candidates(self, source: dict, candidates: list[dict], excluded_urls: set[str], fetch: dict) -> None:
        kept = [c for c in candidates if c["canonical_url"] not in excluded_urls]
        discovered_at = self._now()
        docs = [{**c, "id": uuid.uuid4().hex, "source_id": source["id"], "source_name": source["name"],
                 "source_topics": list(source.get("topics") or []), "discovered_at": discovered_at, "status": "candidate"}
                for c in kept]
        created, duplicates = self.essays.insert_new(docs)
        fetch.update(items_found=len(candidates), essays_created=created, duplicates=duplicates,
                     excluded_by_wiki=len(candidates) - len(kept))
