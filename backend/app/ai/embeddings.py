"""Embeddings: transformam texto em vetores, para pesquisar por significado e não por palavras."""

from functools import lru_cache
from typing import Protocol

from app.core import config


class Embedder(Protocol):
    def embed_passages(self, texts: list[str]) -> list[list[float]]: ...

    def embed_query(self, text: str) -> list[float]: ...


class FastEmbedder:
    """Modelo local (ONNX), sem chamadas à internet depois de descarregado."""

    def __init__(self, model_name: str | None = None) -> None:
        from fastembed import TextEmbedding  # importação pesada: só quando é preciso

        self.model_name = model_name or config.EMBEDDING_MODEL
        self.model = TextEmbedding(
            model_name=self.model_name, cache_dir=str(config.MODEL_CACHE_DIR)
        )

    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return [vector.tolist() for vector in self.model.embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_passages([text])[0]


@lru_cache
def get_embedder() -> Embedder:
    return FastEmbedder()
