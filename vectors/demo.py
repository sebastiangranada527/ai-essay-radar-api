"""Cliente de demostración: lleva el Top al microservicio por gRPC y lo consulta.

Si la API todavía no tiene ranking (stack de Docker recién creado), entra como dueño, ingiere los feeds y
corre el ranking. Después indexa el Top descargando el texto de cada ensayo.

Uso:  python vectors/demo.py ["texto a buscar"]
Variables: RADAR_API (por defecto la URL publicada), VECTORS_ADDR, SEED_PASSWORD, FETCH_CONTENT (1 por defecto).
"""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import grpc  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

import radar_vectors_pb2 as pb  # noqa: E402
import radar_vectors_pb2_grpc as pb_grpc  # noqa: E402

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
API = os.environ.get("RADAR_API", "https://ai-essay-radar-api.vercel.app").rstrip("/")


def call(path, method="GET", token=None, body=None, form=None, timeout=300):
    headers, data = {}, None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
    elif body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    req = urllib.request.Request(API + path, data=data, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r) if r.status != 204 else None


def current_top():
    try:
        return call("/ranking")["entries"]
    except urllib.error.HTTPError as err:
        if err.code != 404:
            raise
    print("La API no tiene ranking todavía: ingiero los feeds y corro el ranking…")
    token = call("/token", "POST", form={"username": "dueno@radar.example", "password": os.environ["SEED_PASSWORD"]})["access_token"]
    run = call("/ingestion/runs", "POST", token, body={})
    print(f"  ingesta: {run['status']}")
    run = call("/ranking/runs", "POST", token)
    print(f"  ranking: {run['status']}, {run.get('ranked', '?')} en el Top")
    return call("/ranking")["entries"]


def show(title, matches):
    print(title)
    for m in matches:
        print(f"  {m.score:.2f}  {m.title} ({m.source_name}) [{m.content_status}]")
        if m.shared_terms:
            print(f"        comparten: {', '.join(m.shared_terms)}")
        if m.excerpt:
            print(f"        «{m.excerpt[:160]}…»")


entries = current_top()
print(f"Top vigente en {API}: {len(entries)} ensayos")

stub = pb_grpc.EssayVectorsStub(grpc.insecure_channel(os.environ.get("VECTORS_ADDR", "localhost:50061")))
essays = [pb.Essay(essay_id=e["essay"]["id"], title=e["essay"]["title"], summary=e["essay"].get("summary") or "",
                   source_name=e["essay"]["source_name"], url=e["essay"]["canonical_url"],
                   topic=(e.get("evaluation") or {}).get("primary_topic") or "") for e in entries]
fetch = os.environ.get("FETCH_CONTENT", "1") == "1"
print(f"IndexEssays ({'descargando el texto de cada página' if fetch else 'solo título y resumen'})…")
reply = stub.IndexEssays(pb.IndexRequest(essays=essays, fetch_content=fetch), timeout=600)
print(f"  indexados {reply.indexed} · texto completo {reply.full_text} · parcial {reply.partial_text} · "
      f"solo resumen {reply.summary_only} · total en la base vectorial {reply.total}\n")

if essays:
    first = essays[0]
    show(f"RelatedEssays para «{first.title}» ({first.source_name}):",
         stub.RelatedEssays(pb.RelatedRequest(essay_id=first.essay_id, k=3)).matches)

query = sys.argv[1] if len(sys.argv) > 1 else "ciencia y cerebro"
show(f"\nSearchByText «{query}»:", stub.SearchByText(pb.SearchRequest(text=query, k=3)).matches)
