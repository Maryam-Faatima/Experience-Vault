"""Embeddings: BGE-small via sentence-transformers when available, hashing fallback otherwise.

The hashing embedder keeps unit tests and offline runs working; reported evaluation numbers must be
produced with EMBEDDER=bge.
"""
from __future__ import annotations

import logging
from typing import Sequence

import numpy as np

from .config import settings

log = logging.getLogger(__name__)
_model = None
_mode = None


class HashingEmbedder:
    dim = 512

    def __init__(self):
        from sklearn.feature_extraction.text import HashingVectorizer
        self.v = HashingVectorizer(n_features=self.dim, alternate_sign=False, norm="l2",
                                   analyzer="word", ngram_range=(1, 2), lowercase=True)

    def encode(self, texts: Sequence[str]) -> np.ndarray:
        return self.v.transform(list(texts)).toarray().astype("float32")


class BGEEmbedder:
    def __init__(self, name: str):
        from sentence_transformers import SentenceTransformer
        self.m = SentenceTransformer(name)

    def encode(self, texts: Sequence[str]) -> np.ndarray:
        return np.asarray(self.m.encode(list(texts), normalize_embeddings=True), dtype="float32")


def _load():
    global _model, _mode
    if _model is not None:
        return _model
    if settings.embedder == "bge":
        try:
            _model, _mode = BGEEmbedder(settings.bge_model), "bge"
            return _model
        except Exception as e:  # missing package or model download blocked
            log.warning("BGE unavailable (%s); using hashing embeddings", e)
    _model, _mode = HashingEmbedder(), "hashing"
    return _model


def mode() -> str:
    _load()
    return _mode or "hashing"


def embed(texts: Sequence[str]) -> list[list[float]]:
    return _load().encode(texts).tolist()


def cosine(a, b) -> float:
    a, b = np.asarray(a, dtype="float32"), np.asarray(b, dtype="float32")
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    return float(a @ b / (na * nb)) if na and nb else 0.0
