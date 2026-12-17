"""Embeddings for policy retrieval.

The OpenAI path is the production encoder. The local path is a deterministic
hashed bag of words used for tests and for running the app without a key.
It is not described as an OpenAI call.
"""

import hashlib
import math
import re

from app.config import get_settings
from app.errors import ConfigurationError

LOCAL_DIMENSIONS = 256


def embed_texts(texts: list[str]) -> list[list[float]]:
    settings = get_settings()
    if settings.embedding_backend == "local":
        return [hash_embed(text) for text in texts]
    if settings.embedding_backend != "openai":
        raise ConfigurationError(
            f"Unknown EMBEDDING_BACKEND '{settings.embedding_backend}'. Use openai or local."
        )
    if not settings.openai_configured:
        raise ConfigurationError(
            "OPENAI_API_KEY is not configured. Set it before embedding policy documents, "
            "or set EMBEDDING_BACKEND=local for the offline hashed encoder."
        )
    from langchain_openai import OpenAIEmbeddings

    model = OpenAIEmbeddings(
        model=settings.openai_embedding_model,
        api_key=settings.openai_api_key,
        request_timeout=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,
    )
    return model.embed_documents(texts)


def embed_query(text: str) -> list[float]:
    return embed_texts([text])[0]


def hash_embed(text: str, dimensions: int = LOCAL_DIMENSIONS) -> list[float]:
    vector = [0.0] * dimensions
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    if not tokens:
        return vector
    for token in tokens:
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:2], "big") % dimensions
        sign = 1.0 if digest[2] % 2 == 0 else -1.0
        vector[index] += sign
    norm = math.sqrt(sum(value * value for value in vector)) or 1.0
    return [value / norm for value in vector]
