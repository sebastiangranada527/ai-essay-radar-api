"""Prueba de humo contra una URL publicada (solo biblioteca estándar).
  SEED_PASSWORD=… python scripts/smoke.py https://<tu-proyecto>.vercel.app
Recorre los criterios: /health, /essays, 401 sin token, login, 201, 201, 409 y limpieza (204)."""
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

USER = os.environ.get("SMOKE_USER", "lector.juan@radar.example")
SLUGS = ["how-to-do-great-work", "you-and-your-research", "politics-and-the-english-language"]


def call(method, url, data=None, token=None, form=False):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    body = None
    if data is not None:
        body = urllib.parse.urlencode(data).encode() if form else json.dumps(data).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded" if form else "application/json"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            raw = r.read()
            return r.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        raw = e.read()
        return e.code, json.loads(raw) if raw else None


def check(label, ok):
    print(("OK    " if ok else "FALLA ") + label)
    return ok


def main():
    if len(sys.argv) < 2 or not os.environ.get("SEED_PASSWORD"):
        sys.exit("Uso: SEED_PASSWORD=… python scripts/smoke.py https://<tu-proyecto>.vercel.app")
    api = sys.argv[1].rstrip("/")
    results = []
    status, _ = call("GET", f"{api}/health")
    results.append(check(f"GET /health -> {status}", status == 200))
    status, essays = call("GET", f"{api}/essays")
    results.append(check(f"GET /essays -> {status} con {len(essays or [])} ensayos", status == 200 and essays))
    status, _ = call("GET", f"{api}/readings")
    results.append(check(f"GET /readings sin token -> {status}", status == 401))
    status, body = call("POST", f"{api}/token", {"username": USER, "password": os.environ["SEED_PASSWORD"]}, form=True)
    if not check(f"POST /token -> {status}", status == 200):
        sys.exit("Sin sesión no se puede seguir: ¿sembraste la base y SEED_PASSWORD es la misma?")
    token = body["access_token"]
    created = []
    for slug in SLUGS[:2]:
        status, body = call("POST", f"{api}/readings", {"slug": slug, "kind": "deep"}, token)
        results.append(check(f"POST /readings ({slug}) -> {status}", status == 201))
        if status == 201:
            created.append(body["id"])
    status, body = call("POST", f"{api}/readings", {"slug": SLUGS[2], "kind": "deep"}, token)
    results.append(check(f"POST /readings (tercera profunda) -> {status} {body}", status == 409))
    for rid in created:
        status, _ = call("DELETE", f"{api}/readings/{rid}", token=token)
        results.append(check(f"DELETE /readings/{rid} -> {status} (limpieza)", status == 204))
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
