"""Microservicio gRPC de vectores del Radar de Ensayos (MVP).

Puertos y adaptadores, igual que la API:
- Embedder: convierte texto en un vector. El MVP usa HashingEmbedder (sin dependencias ni descargas);
  un modelo multilingüe (p. ej. multilingual-e5-small) entra después detrás de la misma interfaz.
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

import radar_vectors_pb2 as pb  # noqa: E402
import radar_vectors_pb2_grpc as pb_grpc  # noqa: E402

DIM = 4096
STOPWORDS = set("""
a al algo como con de del el en entre es esta este esto la las lo los mas mi muy no o para pero por que se sin sobre
su sus un una uno y ya the of and to in is it that for on with as by an be this are was at from or what how about its
into their has have not but they his her we our you your can more than when who which will would also been do does
""".split())


def tokens(text: str) -> list[str]:
    folded = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    return [t for t in re.findall(r"[a-z0-9]+", folded) if len(t) > 2 and t not in STOPWORDS]


class HashingEmbedder:
    """Bolsa de palabras con hashing a DIM dimensiones, normalizada (coseno = producto punto)."""

    def embed(self, text: str) -> list[float]:
        vec = [0.0] * DIM
        for tok in tokens(text):
            h = int.from_bytes(hashlib.sha256(tok.encode()).digest()[:4], "big")
            vec[h % DIM] += 1.0 if (h >> 31) & 1 else -1.0
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]


def cosine(a: list[float], b: list[float]) -> float:
    return max(0.0, sum(x * y for x, y in zip(a, b)))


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
    def __init__(self, store, embedder):
        self.store, self.embedder = store, embedder

    def IndexEssays(self, request, context):
        for e in request.essays:
            text = f"{e.title}. {e.title}. {e.summary} {e.topic}"  # el título pesa doble
            self.store.upsert({
                "essay_id": e.essay_id, "title": e.title, "summary": e.summary, "source_name": e.source_name,
                "url": e.url, "topic": e.topic, "terms": sorted(set(tokens(text))), "vector": self.embedder.embed(text),
            })
        return pb.IndexReply(indexed=len(request.essays), total=self.store.count())

    def _rank(self, vector, terms, exclude, k):
        scored = []
        for doc in self.store.all():
            if doc["essay_id"] == exclude:
                continue
            shared = sorted(set(terms) & set(doc["terms"]))[:5]
            scored.append(pb.Match(essay_id=doc["essay_id"], title=doc["title"], source_name=doc["source_name"],
                                   score=round(cosine(vector, doc["vector"]), 4), shared_terms=shared))
        scored.sort(key=lambda m: m.score, reverse=True)
        return pb.EssayMatches(matches=scored[: k or 5])

    def RelatedEssays(self, request, context):
        doc = self.store.get(request.essay_id)
        if doc is None:
            context.abort(grpc.StatusCode.NOT_FOUND, "Ese ensayo no está indexado.")
        return self._rank(doc["vector"], doc["terms"], doc["essay_id"], request.k)

    def SearchByText(self, request, context):
        if not request.text.strip():
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "El texto de búsqueda está vacío.")
        return self._rank(self.embedder.embed(request.text), tokens(request.text), None, request.k)


def build_store():
    uri = os.environ.get("MONGO_URI")
    if not uri:
        return MemoryVectorStore()
    return MongoVectorStore(uri, os.environ.get("MONGO_DB", "radar_dev"))


def serve(port: int = 50051):
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
    pb_grpc.add_EssayVectorsServicer_to_server(EssayVectorsService(build_store(), HashingEmbedder()), server)
    server.add_insecure_port(f"[::]:{port}")
    server.start()
    print(f"EssayVectors gRPC escuchando en :{port}")
    server.wait_for_termination()


if __name__ == "__main__":
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
    serve(int(os.environ.get("VECTORS_PORT", "50061")))
