"""Adaptador del puerto Embedder sobre Voyage AI (embeddings multilingües).

- Modelo por defecto voyage-4-lite (1024 dimensiones). Los ensayos se envían como input_type="document" y las búsquedas
  como "query", como recomienda Voyage.
- Envía en lotes y, si Voyage responde 429 (límite de uso) o un 5xx, espera y reintenta con espera exponencial.
- Devuelve el mismo formato que HashingEmbedder ({posición: valor}) para que el resto del servicio no cambie.
"""
import json
import time
import urllib.error
import urllib.request

from embedding_errors import EmbeddingError

API_URL = "https://api.voyageai.com/v1/embeddings"
BATCH = 32
RETRIES = 6


class VoyageError(EmbeddingError):
    pass


class VoyageEmbedder:
    def __init__(self, api_key: str, model: str = "voyage-4-lite", post=None, sleep=time.sleep):
        self.api_key, self.model = api_key, model
        self.name = f"voyage:{model}"
        self._post = post or self._http_post
        self._sleep = sleep

    def _http_post(self, payload: dict) -> dict:
        req = urllib.request.Request(API_URL, data=json.dumps(payload).encode(), method="POST", headers={
            "Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.load(r)

    def _call(self, texts: list[str], input_type: str) -> list[list[float]]:
        payload = {"input": texts, "model": self.model, "input_type": input_type, "truncation": True}
        wait = 5.0
        for attempt in range(RETRIES):
            try:
                data = self._post(payload)
                return [row["embedding"] for row in sorted(data["data"], key=lambda r: r["index"])]
            except urllib.error.HTTPError as err:
                if err.code != 429 and err.code < 500 or attempt == RETRIES - 1:
                    raise VoyageError(f"Voyage respondió {err.code}") from err
                self._sleep(wait)
                wait = min(wait * 2, 60)
        raise VoyageError("Voyage no respondió")

    def embed_documents(self, texts: list[str]) -> list[dict[int, float]]:
        out = []
        for i in range(0, len(texts), BATCH):
            out += [dict(enumerate(v)) for v in self._call(texts[i:i + BATCH], "document")]
        return out

    def embed_query(self, text: str) -> dict[int, float]:
        return dict(enumerate(self._call([text], "query")[0]))
