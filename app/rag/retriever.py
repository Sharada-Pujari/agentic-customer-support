"""Semantic policy lookup that refuses to invent missing rules."""

import re

from app.config import get_settings
from app.errors import ConfigurationError
from app.rag.ingest import collection_ready, get_collection

_STOPWORDS = {
    "the",
    "and",
    "for",
    "are",
    "you",
    "your",
    "with",
    "this",
    "that",
    "from",
    "have",
    "has",
    "was",
    "were",
    "what",
    "when",
    "where",
    "how",
    "can",
    "could",
    "please",
    "about",
    "into",
    "does",
    "not",
    "but",
    "our",
    "any",
    "policy",
    "order",
    "orders",
    "item",
    "items",
    "northstar",
    "goods",
    "company",
    "support",
    "tell",
    "also",
    "get",
    "got",
}


def _normalize(token: str) -> str:
    if len(token) > 4 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def content_tokens(text: str) -> set[str]:
    tokens = set()
    for token in re.findall(r"[a-z0-9]+", text.lower()):
        token = _normalize(token)
        if token not in _STOPWORDS and len(token) > 2:
            tokens.add(token)
    return tokens



def _token_overlap(query_tokens: set[str], chunk_tokens: set[str]) -> set[str]:
    """Shared terms, plus a prefix match so cancel aligns with cancellation."""
    shared = set(query_tokens & chunk_tokens)
    for query_token in query_tokens:
        if len(query_token) < 5:
            continue
        for chunk_token in chunk_tokens:
            if chunk_token.startswith(query_token) or query_token.startswith(chunk_token):
                shared.add(query_token)
                break
    return shared


def retrieve_policy(query: str) -> dict:
    cleaned = (query or "").strip()
    if len(cleaned) < 3:
        return {
            "ok": False,
            "verified": False,
            "error": "invalid_input",
            "chunks": [],
            "message": "A policy question is required.",
        }
    settings = get_settings()
    if settings.embedding_backend == "openai" and not settings.openai_configured:
        raise ConfigurationError(
            "OPENAI_API_KEY is not configured, so policy documents cannot be retrieved. "
            "Set the key or use EMBEDDING_BACKEND=local."
        )
    if not collection_ready():
        return {
            "ok": False,
            "verified": False,
            "error": "policies_unavailable",
            "chunks": [],
            "message": "Policy documents are unavailable, so this cannot be verified.",
        }

    from app.rag.embeddings import embed_query

    try:
        vector = embed_query(cleaned)
        collection = get_collection()
        found = collection.query(
            query_embeddings=[vector],
            n_results=settings.policy_top_k,
            include=["documents", "metadatas", "distances"],
        )
    except ConfigurationError:
        raise
    except Exception:
        return {
            "ok": False,
            "verified": False,
            "error": "policies_unavailable",
            "chunks": [],
            "message": "Policy documents are unavailable, so this cannot be verified.",
        }

    documents = (found.get("documents") or [[]])[0]
    metadatas = (found.get("metadatas") or [[]])[0]
    distances = (found.get("distances") or [[]])[0]
    query_tokens = content_tokens(cleaned)
    chunks = []
    for text, metadata, distance in zip(documents, metadatas, distances):
        metadata = metadata or {}
        shared = _token_overlap(query_tokens, content_tokens(text or ""))
        distinctive = {token for token in shared if len(token) >= 6}
        local_match = settings.embedding_backend == "local" and (len(shared) >= 2 or bool(distinctive))
        semantic_match = distance is not None and float(distance) <= settings.policy_max_distance
        # The hashed encoder is lexical. Require shared terms so an unrelated
        # query is not presented as a grounded policy answer. OpenAI retrieval
        # relies on cosine distance.
        accepted = local_match or (settings.embedding_backend == "openai" and semantic_match)
        if settings.embedding_backend == "local" and not local_match:
            accepted = False
        if not accepted:
            continue
        chunks.append(
            {
                "source": metadata.get("source", "policy"),
                "policy_type": metadata.get("policy_type", ""),
                "chunk_index": metadata.get("chunk_index", 0),
                "distance": float(distance) if distance is not None else None,
                "text": (text or "")[:800],
            }
        )
    if not chunks:
        return {
            "ok": True,
            "verified": False,
            "chunks": [],
            "message": "I cannot verify that from the company policy documents.",
        }
    return {
        "ok": True,
        "verified": True,
        "chunks": chunks,
        "message": "Relevant policy passages were found.",
    }
