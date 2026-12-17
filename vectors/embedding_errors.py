"""Errores compartidos por los adaptadores Embedder."""


class EmbeddingError(RuntimeError):
    """Un Embedder remoto no pudo generar los vectores (límite de uso, red, clave)."""
