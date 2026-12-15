"""Prueba de humo contra una URL publicada (solo biblioteca estándar).
  SEED_PASSWORD=… python scripts/smoke.py https://<tu-proyecto>.vercel.app
Recorre: /health, GET /ranking (200 o 404), GET /sources, 401 sin token, login del owner, y el criterio 2:
POST /sources 201 → repetida 409 → DELETE 204. Sale con código distinto de cero si algo falla."""
import json
import os
import secrets
import sys
import urllib.error
import urllib.parse
import urllib.request

USER = os.environ.get("SMOKE_USER", "dueno@radar.example")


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
        try:
            return e.code, json.loads(raw) if raw else None
        except ValueError:
            return e.code, None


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
    status, _ = call("GET", f"{api}/ranking")
    note = "hay ranking" if status == 200 else "todavía no hay ranking"
    results.append(check(f"GET /ranking -> {status} ({note})", status in (200, 404)))
    status, _ = call("GET", f"{api}/sources")
    results.append(check(f"GET /sources -> {status}", status == 200))
    url = f"https://example.com/smoke-{secrets.token_hex(4)}/feed"
    status, _ = call("POST", f"{api}/sources", {"name": "Humo", "feed_url": url})
    results.append(check(f"POST /sources sin token -> {status}", status == 401))
    status, body = call("POST", f"{api}/token", {"username": USER, "password": os.environ["SEED_PASSWORD"]}, form=True)
    if not check(f"POST /token -> {status}", status == 200):
        sys.exit("Sin sesión no se puede seguir: ¿sembraste la base y SEED_PASSWORD es la misma?")
    token = body["access_token"]
    status, body = call("POST", f"{api}/sources", {"name": "Humo", "feed_url": url}, token)
    created = status == 201
    results.append(check(f"POST /sources -> {status}", created))
    status, body2 = call("POST", f"{api}/sources", {"name": "Humo", "feed_url": url}, token)
    results.append(check(f"POST /sources repetida -> {status} {body2}", status == 409))
    if created:
        status, _ = call("DELETE", f"{api}/sources/{body['id']}", token=token)
        results.append(check(f"DELETE /sources/{{id}} -> {status}", status == 204))
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
