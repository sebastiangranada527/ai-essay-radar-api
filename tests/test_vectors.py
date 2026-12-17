"""Microservicio gRPC de vectores: servidor real en un puerto libre, almacén en memoria."""
import os
import sys
from concurrent import futures

import grpc
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "vectors"))
import radar_vectors_pb2 as pb  # noqa: E402
import radar_vectors_pb2_grpc as pb_grpc  # noqa: E402
from server import EssayVectorsService, HashingEmbedder, MemoryVectorStore  # noqa: E402

ESSAYS = [
    pb.Essay(essay_id="a", title="Counting neurons in a small brain", summary="Neuroscience and explanation", source_name="Quanta"),
    pb.Essay(essay_id="b", title="The brain as a prediction machine", summary="Neuroscience of perception", source_name="Aeon"),
    pb.Essay(essay_id="c", title="Ciudades que se piensan", summary="Urbanismo y vida en la calle", source_name="Anfibia"),
]


@pytest.fixture
def stub():
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=2))
    pb_grpc.add_EssayVectorsServicer_to_server(EssayVectorsService(MemoryVectorStore(), HashingEmbedder()), server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    yield pb_grpc.EssayVectorsStub(grpc.insecure_channel(f"127.0.0.1:{port}"))
    server.stop(None)


def test_index_is_idempotent(stub):
    assert stub.IndexEssays(pb.IndexRequest(essays=ESSAYS)).total == 3
    assert stub.IndexEssays(pb.IndexRequest(essays=ESSAYS[:1])).total == 3


def test_related_puts_the_closest_essay_first(stub):
    stub.IndexEssays(pb.IndexRequest(essays=ESSAYS))
    matches = stub.RelatedEssays(pb.RelatedRequest(essay_id="a", k=2)).matches
    assert matches[0].essay_id == "b" and "neuroscience" in matches[0].shared_terms
    assert all(m.essay_id != "a" for m in matches)


def test_search_by_text_finds_by_meaning_words(stub):
    stub.IndexEssays(pb.IndexRequest(essays=ESSAYS))
    assert stub.SearchByText(pb.SearchRequest(text="urbanismo en la ciudad", k=1)).matches[0].essay_id == "c"


def test_unknown_essay_is_not_found(stub):
    with pytest.raises(grpc.RpcError) as err:
        stub.RelatedEssays(pb.RelatedRequest(essay_id="zzz", k=3))
    assert err.value.code() == grpc.StatusCode.NOT_FOUND


def test_downloaded_text_is_chunked_and_reported():
    import fetcher
    long_text = " ".join(["neurons explanation brain"] * 300)  # 900 palabras -> completo, 4 fragmentos
    svc = EssayVectorsService(MemoryVectorStore(), HashingEmbedder(), fetch=lambda url: (long_text, fetcher.FULL))
    essay = pb.Essay(essay_id="x", title="Brains", summary="", source_name="Quanta", url="https://example.org/x")
    reply = svc.IndexEssays(pb.IndexRequest(essays=[essay], fetch_content=True), None)
    assert (reply.full_text, reply.summary_only) == (1, 0)
    doc = svc.store.get("x")
    assert len(doc["chunks"]) == 4 and all(len(c["excerpt"]) <= 220 for c in doc["chunks"])
    assert "text" not in doc  # nunca se guarda el texto completo


def test_fetch_status_falls_back_to_summary_only():
    import fetcher
    assert fetcher.fetch_essay_text("https://x", download=lambda u: None) == ("", fetcher.SUMMARY_ONLY)
    html = "<html><body><article><p>" + "palabra " * 100 + "</p></article></body></html>"
    text, status = fetcher.fetch_essay_text("https://x", download=lambda u: html)
    assert status == fetcher.PARTIAL and text


def test_internal_addresses_are_never_downloaded():
    import fetcher
    assert fetcher.download_html("http://127.0.0.1/admin") is None
    assert fetcher.download_html("file:///etc/passwd") is None


@pytest.mark.parametrize("n_words, expected", [(260, 1), (510, 2), (250, 1), (0, 0)])
def test_short_tail_joins_the_previous_chunk(n_words, expected):
    import fetcher
    pieces = fetcher.chunk(" ".join(["w"] * n_words))
    assert len(pieces) == expected and sum(len(p.split()) for p in pieces) == n_words


def test_voyage_batches_documents_and_marks_queries():
    from voyage import BATCH, VoyageEmbedder
    calls = []

    def post(payload):
        calls.append((len(payload["input"]), payload["input_type"]))
        return {"data": [{"index": i, "embedding": [1.0, 0.0]} for i in range(len(payload["input"]))]}

    emb = VoyageEmbedder("k", post=post)
    assert len(emb.embed_documents(["t"] * (BATCH + 3))) == BATCH + 3
    emb.embed_query("hola")
    assert calls == [(BATCH, "document"), (3, "document"), (1, "query")]


def test_voyage_retries_when_rate_limited():
    import urllib.error

    from voyage import VoyageEmbedder
    attempts, waits = [], []

    def post(payload):
        attempts.append(1)
        if len(attempts) < 3:
            raise urllib.error.HTTPError("u", 429, "rate", {}, None)
        return {"data": [{"index": 0, "embedding": [0.6, 0.8]}]}

    emb = VoyageEmbedder("k", post=post, sleep=waits.append)
    assert emb.embed_query("x") == {0: 0.6, 1: 0.8}
    assert waits == [5.0, 10.0]


def test_vectors_from_another_model_are_not_compared():
    store = MemoryVectorStore()
    svc = EssayVectorsService(store, HashingEmbedder())
    svc.IndexEssays(pb.IndexRequest(essays=ESSAYS), None)
    store.docs["b"]["model"] = "voyage:voyage-4-lite"
    ids = [m.essay_id for m in svc.SearchByText(pb.SearchRequest(text="brain neuroscience", k=5), None).matches]
    assert "b" not in ids


def test_rate_limited_search_is_reported_as_resource_exhausted():
    from embedding_errors import EmbeddingError

    class Limited(HashingEmbedder):
        def embed_query(self, text):
            raise EmbeddingError("429")

    server = grpc.server(futures.ThreadPoolExecutor(max_workers=1))
    pb_grpc.add_EssayVectorsServicer_to_server(EssayVectorsService(MemoryVectorStore(), Limited()), server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    try:
        stub = pb_grpc.EssayVectorsStub(grpc.insecure_channel(f"127.0.0.1:{port}"))
        with pytest.raises(grpc.RpcError) as err:
            stub.SearchByText(pb.SearchRequest(text="x", k=1))
        assert err.value.code() == grpc.StatusCode.RESOURCE_EXHAUSTED
    finally:
        server.stop(None)


def test_gemini_normalizes_marks_tasks_and_waits_on_429():
    import io
    import json
    import urllib.error

    from gemini import GeminiEmbedder
    sent, waits = [], []

    def post(payload):
        sent.append(payload["requests"][0]["taskType"])
        if len(sent) == 1:
            body = json.dumps({"error": {"details": [{"retryDelay": "15s"}]}}).encode()
            raise urllib.error.HTTPError("u", 429, "quota", {}, io.BytesIO(body))
        return {"embeddings": [{"values": [3.0, 4.0]} for _ in payload["requests"]]}

    emb = GeminiEmbedder("k", post=post, sleep=waits.append)
    assert emb.embed_documents(["a", "b"]) == [{0: 0.6, 1: 0.8}, {0: 0.6, 1: 0.8}]
    emb.embed_query("q")
    assert sent == ["RETRIEVAL_DOCUMENT", "RETRIEVAL_DOCUMENT", "RETRIEVAL_QUERY"] and waits == [16.0]


def test_embedder_choice_follows_the_environment(monkeypatch):
    from server import build_embedder
    for name in ("EMBEDDINGS_PROVIDER", "GEMINI_API_KEY", "VOYAGE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    assert build_embedder().name == "hashing-4096"
    monkeypatch.setenv("VOYAGE_API_KEY", "v")
    assert build_embedder().name.startswith("voyage:")
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    assert build_embedder().name.startswith("gemini:")
    monkeypatch.setenv("EMBEDDINGS_PROVIDER", "voyage")
    assert build_embedder().name.startswith("voyage:")
