"""Microservicio gRPC de vectores del Radar de Ensayos (MVP).

Puertos y adaptadores, igual que la API:
- Embedder: convierte texto en un vector. GeminiEmbedder (gemini-embedding-001) o VoyageEmbedder (voyage-4-lite),
  ambos multilingües; sin clave, HashingEmbedder (bolsa de palabras, sin red). Ver build_embedder(). Cada documento
  guarda con qué modelo se creó.
- VectorStore: guarda y consulta vectores. MongoVectorStore usa la colección `essay_vectors` de Atlas;
  MemoryVectorStore sirve para pruebas.

Uso:  python vectors/server.py            (lee MONGO_URI / MONGO_DB del .env; sin MONGO_URI usa memoria)
"""
import hashlib
import math
import os
import re
import sys
import unicodedata
from concurrent import futures

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import grpc  # noqa: E402

import fetcher  # noqa: E402
from embedding_errors import EmbeddingError  # noqa: E402
import radar_vectors_pb2 as pb  # noqa: E402
import radar_vectors_pb2_grpc as pb_grpc  # noqa: E402

DIM = 4096
STOPWORDS = set("""
a al algo como con de del el en entre es esta este esto la las lo los mas mi muy no o para pero por que se sin sobre
su sus un una uno y ya the of and to in is it that for on with as by an be this are was at from or what how about its
into their has have not but they his her we our you your can more than when who which will would also been do does
one two were time where way there them then these those some what just like even most many much very only own same such
other into over after before through while because could should might must may said says make made get got being had
him she out all any each few new now here why yes did its also among upon whose itself ever never still yet well
ser son fue han hay mas sus les nos ese esa eso esos esas estos estas sino tambien porque cuando donde como cada
todo toda todos todas otro otra otros otras mismo misma puede pueden hace hacer sido tiene tienen entre hasta desde
durante aunque mientras solo tan tanto muy ella ellos ellas era eran asi aqui alla ahora antes despues
""".split())


def tokens(text: str) -> list[str]:
    folded = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return [t for t in re.findall(r"[a-z0-9]+", folded) if len(t) > 2 and t not in STOPWORDS]


class HashingEmbedder:
    """Bolsa de palabras con hashing a DIM dimensiones, normalizada (coseno = producto punto).

    Devuelve un vector disperso {posición: valor}: con textos largos casi todas las posiciones son 0,
    así cada fragmento ocupa poco en Mongo. Se guarda como {"i": [...], "v": [...]}.
    """

    name = "hashing-4096"

    def embed_documents(self, texts: list[str]) -> list[dict[int, float]]:
        return [self.embed(t) for t in texts]

    def embed_query(self, text: str) -> dict[int, float]:
        return self.embed(text)

    def embed(self, text: str) -> dict[int, float]:
        vec: dict[int, float] = {}
        for tok in tokens(text):
            h = int.from_bytes(hashlib.sha256(tok.encode()).digest()[:4], "big")
            vec[h % DIM] = vec.get(h % DIM, 0.0) + (1.0 if (h >> 31) & 1 else -1.0)
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        return {i: v / norm for i, v in vec.items() if v}


def pack(vec: dict[int, float]) -> dict:
    return {"i": list(vec.keys()), "v": [round(x, 5) for x in vec.values()]}


def unpack(packed: dict) -> dict[int, float]:
    return dict(zip(packed["i"], packed["v"]))


def cosine(a: dict[int, float], b: dict[int, float]) -> float:
    if len(a) > len(b):
        a, b = b, a
    return max(0.0, sum(v * b.get(i, 0.0) for i, v in a.items()))


def mean_vector(vectors: list[dict[int, float]]) -> dict[int, float]:
    total: dict[int, float] = {}
    for vec in vectors:
        for i, v in vec.items():
            total[i] = total.get(i, 0.0) + v
    norm = math.sqrt(sum(v * v for v in total.values())) or 1.0
    return {i: v / norm for i, v in total.items()}


def top_terms(text: str, n: int = 40) -> list[str]:
    counts: dict[str, int] = {}
    for t in tokens(text):
        counts[t] = counts.get(t, 0) + 1
    return [t for t, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:n]]


class MemoryVectorStore:
    def __init__(self):
        self.docs: dict[str, dict] = {}

    def upsert(self, doc: dict) -> None:
        self.docs[doc["essay_id"]] = doc

    def get(self, essay_id: str) -> dict | None:
        return self.docs.get(essay_id)

    def all(self) -> list[dict]:
        return list(self.docs.values())

    def count(self) -> int:
        return len(self.docs)


class MongoVectorStore:
    def __init__(self, uri: str, db_name: str):
        from pymongo import MongoClient
        self.col = MongoClient(uri, serverSelectionTimeoutMS=5000)[db_name]["essay_vectors"]
        self.col.create_index("essay_id", unique=True)

    def upsert(self, doc: dict) -> None:
        self.col.replace_one({"essay_id": doc["essay_id"]}, doc, upsert=True)

    def get(self, essay_id: str) -> dict | None:
        return self.col.find_one({"essay_id": essay_id}, {"_id": 0})

    def all(self) -> list[dict]:
        return list(self.col.find({}, {"_id": 0}))

    def count(self) -> int:
        return self.col.count_documents({})


class EssayVectorsService(pb_grpc.EssayVectorsServicer):
    def __init__(self, store, embedder, fetch=None):
        self.store, self.embedder = store, embedder
        self.fetch = fetch or fetcher.fetch_essay_text

    def _document(self, e, fetch_content: bool) -> dict:
        body, status = self.fetch(e.url) if fetch_content and e.url else ("", fetcher.SUMMARY_ONLY)
        head = f"{e.title}. {e.summary} {e.topic}".strip()
        size = getattr(self.embedder, "chunk_words", fetcher.CHUNK_WORDS)
        pieces = fetcher.chunk(body, size) or [e.summary or e.title]
        # cada fragmento lleva el título como contexto; una sola llamada por ensayo (en lotes)
        vectors = self.embedder.embed_documents([f"{head}\n\n{p}" for p in pieces])
        chunks = [{"excerpt": p[:220], "vector": pack(v)} for p, v in zip(pieces, vectors)]
        return {
            "essay_id": e.essay_id, "title": e.title, "summary": e.summary, "source_name": e.source_name,
            "url": e.url, "topic": e.topic, "content_status": status, "words": len(body.split()),
            "model": self.embedder.name, "terms": top_terms(f"{head} {head} {body}"),
            "vector": pack(mean_vector(vectors)),  # el ensayo = promedio de sus fragmentos
            "chunks": chunks,
        }

    def _embedding_failed(self, context, err):
        print(f"embeddings: {err}", flush=True)
        context.abort(grpc.StatusCode.RESOURCE_EXHAUSTED,
                      "El proveedor de embeddings rechazó la petición (límite de uso). Intenta en un minuto.")

    def IndexEssays(self, request, context):
        try:
            return self._index(request)
        except EmbeddingError as err:
            self._embedding_failed(context, err)

    def _index(self, request):
        counts = {fetcher.FULL: 0, fetcher.PARTIAL: 0, fetcher.SUMMARY_ONLY: 0}
        for e in request.essays:
            doc = self._document(e, request.fetch_content)
            counts[doc["content_status"]] += 1
            self.store.upsert(doc)
        return pb.IndexReply(indexed=len(request.essays), total=self.store.count(), full_text=counts[fetcher.FULL],
                             partial_text=counts[fetcher.PARTIAL], summary_only=counts[fetcher.SUMMARY_ONLY])

    def _rank(self, vector, terms, exclude, k):
        scored = []
        for doc in self.store.all():
            if doc["essay_id"] == exclude or doc.get("model", "hashing-4096") != self.embedder.name:
                continue  # vectores de otro modelo no se pueden comparar: hay que reindexar
            best = max(doc["chunks"], key=lambda c: cosine(vector, unpack(c["vector"])))
            score = max(cosine(vector, unpack(doc["vector"])), cosine(vector, unpack(best["vector"])))
            shared = [t for t in terms if t in set(doc["terms"])][:5]
            scored.append(pb.Match(essay_id=doc["essay_id"], title=doc["title"], source_name=doc["source_name"],
                                   score=round(score, 4), shared_terms=shared, excerpt=best["excerpt"],
                                   content_status=doc.get("content_status", fetcher.SUMMARY_ONLY)))
        scored.sort(key=lambda m: m.score, reverse=True)
        return pb.EssayMatches(matches=scored[: k or 5])

    def RelatedEssays(self, request, context):
        doc = self.store.get(request.essay_id)
        if doc is None or doc.get("model", "hashing-4096") != self.embedder.name:
            context.abort(grpc.StatusCode.NOT_FOUND, "Ese ensayo no está indexado.")
        return self._rank(unpack(doc["vector"]), doc["terms"], doc["essay_id"], request.k)

    def SearchByText(self, request, context):
        if not request.text.strip():
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "El texto de búsqueda está vacío.")
        try:
            vector = self.embedder.embed_query(request.text)
        except EmbeddingError as err:
            self._embedding_failed(context, err)
        return self._rank(vector, tokens(request.text), None, request.k)


def build_store():
    uri = os.environ.get("MONGO_URI")
    if not uri:
        return MemoryVectorStore()
    return MongoVectorStore(uri, os.environ.get("MONGO_DB", "radar_dev"))


def build_embedder():
    """EMBEDDINGS_PROVIDER=gemini|voyage|hashing. Sin él: gemini si hay GEMINI_API_KEY, luego voyage, luego hashing."""
    def key(name):
        return os.environ.get(name, "").strip().strip('"')
    default = "gemini" if key("GEMINI_API_KEY") else "voyage" if key("VOYAGE_API_KEY") else "hashing"
    provider = key("EMBEDDINGS_PROVIDER").lower() or default
    if provider == "gemini" and key("GEMINI_API_KEY"):
        from gemini import GeminiEmbedder
        return GeminiEmbedder(key("GEMINI_API_KEY"), key("GEMINI_EMBED_MODEL") or "gemini-embedding-001")
    if provider == "voyage" and key("VOYAGE_API_KEY"):
        from voyage import VoyageEmbedder
        return VoyageEmbedder(key("VOYAGE_API_KEY"), key("VOYAGE_MODEL") or "voyage-4-lite")
    return HashingEmbedder()


def serve(port: int = 50051):
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
    embedder = build_embedder()
    pb_grpc.add_EssayVectorsServicer_to_server(EssayVectorsService(build_store(), embedder), server)
    server.add_insecure_port(f"[::]:{port}")  # en Docker: 0.0.0.0 dentro de la red de compose
    server.start()
    print(f"EssayVectors gRPC escuchando en :{port} con {embedder.name}", flush=True)
    server.wait_for_termination()


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
    serve(int(os.environ.get("VECTORS_PORT", "50061")))
