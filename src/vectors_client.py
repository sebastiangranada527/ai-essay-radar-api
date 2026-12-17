"""Adaptador gRPC hacia el microservicio de vectores (vectors/).

La API no depende de él para nada más: si VECTORS_ADDR no está definido, los stubs no vienen en el despliegue
(Vercel) o el servicio no responde, se lanza VectorsUnavailable y la ruta responde 503.
"""
import os
import sys

UNAVAILABLE = "El microservicio de vectores no está disponible en este despliegue."


class VectorsUnavailable(Exception):
    pass


def _modules():
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, os.path.join(here, "..", "vectors"))
    try:
        import grpc
        import radar_vectors_pb2 as pb
        import radar_vectors_pb2_grpc as pb_grpc
    except ImportError as err:
        raise VectorsUnavailable(UNAVAILABLE) from err
    return grpc, pb, pb_grpc


def _match(m) -> dict:
    return {"essay_id": m.essay_id, "title": m.title, "source_name": m.source_name, "score": round(m.score, 3),
            "shared_terms": list(m.shared_terms), "excerpt": m.excerpt, "content_status": m.content_status}


class VectorsClient:
    def __init__(self, addr: str | None = None):
        self.addr = addr or os.environ.get("VECTORS_ADDR")
        if not self.addr:
            raise VectorsUnavailable(UNAVAILABLE)
        self.grpc, self.pb, pb_grpc = _modules()
        self.stub = pb_grpc.EssayVectorsStub(self.grpc.insecure_channel(self.addr))

    def _call(self, method, request, timeout):
        try:
            return method(request, timeout=timeout)
        except self.grpc.RpcError as err:
            if err.code() == self.grpc.StatusCode.NOT_FOUND:
                raise LookupError(err.details()) from err
            if err.code() == self.grpc.StatusCode.RESOURCE_EXHAUSTED:
                raise VectorsUnavailable(err.details()) from err
            raise VectorsUnavailable(UNAVAILABLE) from err

    def index(self, entries: list[dict], fetch_content: bool = True) -> dict:
        essays = [self.pb.Essay(essay_id=e["essay"]["id"], title=e["essay"]["title"], summary=e["essay"].get("summary") or "",
                                source_name=e["essay"]["source_name"], url=e["essay"]["canonical_url"],
                                topic=(e.get("evaluation") or {}).get("primary_topic") or "") for e in entries]
        r = self._call(self.stub.IndexEssays, self.pb.IndexRequest(essays=essays, fetch_content=fetch_content), 600)
        return {"indexed": r.indexed, "total": r.total, "full_text": r.full_text, "partial_text": r.partial_text,
                "summary_only": r.summary_only}

    def related(self, essay_id: str, k: int = 3) -> list[dict]:
        r = self._call(self.stub.RelatedEssays, self.pb.RelatedRequest(essay_id=essay_id, k=k), 30)
        return [_match(m) for m in r.matches]

    def search(self, text: str, k: int = 5) -> list[dict]:
        r = self._call(self.stub.SearchByText, self.pb.SearchRequest(text=text, k=k), 30)
        return [_match(m) for m in r.matches]
