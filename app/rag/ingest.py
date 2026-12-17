"""Load, split, embed, and store company policy documents in ChromaDB."""

import json
from pathlib import Path

from app.config import get_settings
from app.rag.embeddings import embed_texts

DOCUMENT_DIR = Path(__file__).resolve().parent / "documents"
_COLLECTION = None


def policy_type_for(filename: str) -> str:
    return filename.removesuffix(".md").replace("_policy", "").replace("_", " ")


def load_policy_files(directory: Path | None = None) -> list[dict]:
    folder = directory or DOCUMENT_DIR
    documents = []
    for path in sorted(folder.glob("*.md")):
        documents.append(
            {
                "source": path.name,
                "policy_type": policy_type_for(path.name),
                "text": path.read_text(encoding="utf-8").strip(),
            }
        )
    return documents


def split_documents(documents: list[dict]) -> list[dict]:
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    splitter = RecursiveCharacterTextSplitter(chunk_size=500, chunk_overlap=80)
    chunks = []
    for document in documents:
        parts = splitter.split_text(document["text"])
        for index, part in enumerate(parts):
            chunks.append(
                {
                    "id": f"{document['source']}-{index}",
                    "text": part,
                    "metadata": {
                        "source": document["source"],
                        "policy_type": document["policy_type"],
                        "chunk_index": index,
                    },
                }
            )
    return chunks


def _client():
    import chromadb
    from chromadb.config import Settings as ChromaSettings

    path = Path(get_settings().chroma_persist_dir)
    path.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(
        path=str(path),
        settings=ChromaSettings(anonymized_telemetry=False),
    )


def _marker_path() -> Path:
    return Path(get_settings().chroma_persist_dir) / "embedding_backend.json"


def collection_ready() -> bool:
    marker = _marker_path()
    if not marker.exists():
        return False
    recorded = json.loads(marker.read_text(encoding="utf-8"))
    return recorded.get("backend") == get_settings().embedding_backend and recorded.get("count", 0) > 0


def get_collection():
    settings = get_settings()
    client = _client()
    return client.get_or_create_collection(
        name=settings.chroma_collection,
        metadata={"hnsw:space": "cosine"},
    )


def ingest_policies(extra_documents: list[tuple[str, str]] | None = None) -> int:
    """Replace the policy collection with the current document set."""
    documents = load_policy_files()
    for name, text in extra_documents or []:
        documents.append({"source": name, "policy_type": policy_type_for(name), "text": text.strip()})
    chunks = split_documents(documents)
    if not chunks:
        raise RuntimeError("No policy documents were found to ingest.")
    settings = get_settings()
    vectors = embed_texts([chunk["text"] for chunk in chunks])
    client = _client()
    try:
        client.delete_collection(settings.chroma_collection)
    except Exception:
        pass
    collection = client.get_or_create_collection(
        name=settings.chroma_collection,
        metadata={"hnsw:space": "cosine"},
    )
    collection.upsert(
        ids=[chunk["id"] for chunk in chunks],
        documents=[chunk["text"] for chunk in chunks],
        metadatas=[chunk["metadata"] for chunk in chunks],
        embeddings=vectors,
    )
    _marker_path().parent.mkdir(parents=True, exist_ok=True)
    _marker_path().write_text(
        json.dumps({"backend": settings.embedding_backend, "count": len(chunks)}),
        encoding="utf-8",
    )
    return len(chunks)
