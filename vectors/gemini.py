"""Adaptador del puerto Embedder sobre la API de Gemini (Google AI Studio).

- Modelo gemini-embedding-001 a 768 dimensiones (Matryoshka): menos peso en Atlas con buena calidad. Fuera de 3072
  dimensiones Google pide normalizar a mano, así que cada vector se normaliza aquí.
- taskType RETRIEVAL_DOCUMENT para los fragmentos y RETRIEVAL_QUERY para las búsquedas.
- Plan gratuito: 100 textos por minuto (medido el 2026-12-16). Si responde 429, espera el retryDelay que indica
  Google y reintenta. Por eso usa fragmentos largos (CHUNK_WORDS): el modelo lee hasta 8.192 tokens por texto.
"""
import json
import math
import re
import time
import urllib.error
import urllib.request

from embedding_errors import EmbeddingError

BASE = "https://generativelanguage.googleapis.com/v1beta/models"
BATCH = 50
RETRIES = 8


def _normalize(values: list[float]) -> dict[int, float]:
    norm = math.sqrt(sum(v * v for v in values)) or 1.0
    return {i: v / norm for i, v in enumerate(values)}


class GeminiEmbedder:
    chunk_words = 800

    def __init__(self, api_key: str, model: str = "gemini-embedding-001", dims: int = 768, post=None, sleep=time.sleep):
        self.api_key, self.model, self.dims = api_key, model, dims
        self.name = f"gemini:{model}:{dims}"
        self._post = post or self._http_post
        self._sleep = sleep

    def _http_post(self, payload: dict) -> dict:
        req = urllib.request.Request(f"{BASE}/{self.model}:batchEmbedContents", data=json.dumps(payload).encode(),
                                     method="POST", headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.load(r)

    @staticmethod
    def _retry_delay(err: urllib.error.HTTPError) -> float:
        try:
            details = json.load(err).get("error", {}).get("details", [])
            delay = next(d["retryDelay"] for d in details if "retryDelay" in d)
            return float(re.sub(r"[^0-9.]", "", delay)) + 1
        except Exception:
            return 15.0

    def _call(self, texts: list[str], task: str) -> list[list[float]]:
        payload = {"requests": [{"model": f"models/{self.model}", "content": {"parts": [{"text": t}]}, "taskType": task,
                                 "outputDimensionality": self.dims} for t in texts]}
        for attempt in range(RETRIES):
            try:
                return [e["values"] for e in self._post(payload)["embeddings"]]
            except urllib.error.HTTPError as err:
                if err.code != 429 and err.code < 500 or attempt == RETRIES - 1:
                    raise EmbeddingError(f"Gemini respondió {err.code}") from err
                self._sleep(self._retry_delay(err) if err.code == 429 else 5.0)
        raise EmbeddingError("Gemini no respondió")

    def embed_documents(self, texts: list[str]) -> list[dict[int, float]]:
        out = []
        for i in range(0, len(texts), BATCH):
            out += [_normalize(v) for v in self._call(texts[i:i + BATCH], "RETRIEVAL_DOCUMENT")]
        return out

    def embed_query(self, text: str) -> dict[int, float]:
        return _normalize(self._call([text], "RETRIEVAL_QUERY")[0])
