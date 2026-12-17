"""Cliente de demostración: lleva el Top vigente al microservicio por gRPC y lo consulta.

Lee el Top de la API publicada (GET /ranking) y lo indexa en el microservicio.
Uso:  python vectors/demo.py ["texto a buscar"]
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import grpc  # noqa: E402
from dotenv import load_dotenv  # noqa: E402
import json  # noqa: E402
import urllib.request  # noqa: E402

import radar_vectors_pb2 as pb  # noqa: E402
import radar_vectors_pb2_grpc as pb_grpc  # noqa: E402

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
API = os.environ.get("RADAR_API", "https://ai-essay-radar-api.vercel.app")
with urllib.request.urlopen(f"{API}/ranking", timeout=20) as r:  # el Top vigente, desde la API publicada
    entries = json.load(r)["entries"]
print(f"Top vigente: {len(entries)} ensayos")

stub = pb_grpc.EssayVectorsStub(grpc.insecure_channel(os.environ.get("VECTORS_ADDR", "localhost:50061")))

essays = [pb.Essay(essay_id=e["essay"]["id"], title=e["essay"]["title"], summary=e["essay"].get("summary") or "",
                   source_name=e["essay"]["source_name"], url=e["essay"]["canonical_url"],
                   topic=(e.get("evaluation") or {}).get("primary_topic") or "") for e in entries]
reply = stub.IndexEssays(pb.IndexRequest(essays=essays))
print(f"IndexEssays -> indexados {reply.indexed}, total en la base vectorial {reply.total}\n")

if essays:
    first = essays[0]
    print(f"RelatedEssays para «{first.title}» ({first.source_name}):")
    for m in stub.RelatedEssays(pb.RelatedRequest(essay_id=first.essay_id, k=3)).matches:
        print(f"  {m.score:.2f}  {m.title} ({m.source_name})  comparten: {', '.join(m.shared_terms) or '-'}")

query = sys.argv[1] if len(sys.argv) > 1 else "ciencia y cerebro"
print(f"\nSearchByText «{query}»:")
for m in stub.SearchByText(pb.SearchRequest(text=query, k=3)).matches:
    print(f"  {m.score:.2f}  {m.title} ({m.source_name})  comparten: {', '.join(m.shared_terms) or '-'}")
