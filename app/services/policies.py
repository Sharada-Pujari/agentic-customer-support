"""Admin policy files. Bundled policies stay in the package; uploads live in data/policies."""

from __future__ import annotations

import re
from pathlib import Path

from app.rag.ingest import DOCUMENT_DIR, ingest_policies, policy_type_for

UPLOAD_DIR = Path(__file__).resolve().parents[2] / "data" / "policies"
_NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{0,40}\.md$")


def list_policies() -> list[dict]:
    rows = []
    for path in sorted(DOCUMENT_DIR.glob("*.md")):
        rows.append({"filename": path.name, "policy_type": policy_type_for(path.name), "source": "bundled"})
    if UPLOAD_DIR.exists():
        for path in sorted(UPLOAD_DIR.glob("*.md")):
            rows.append({"filename": path.name, "policy_type": policy_type_for(path.name), "source": "uploaded"})
    return rows


def save_policy(filename: str, text: str) -> str | None:
    name = filename.strip().lower()
    if not _NAME.fullmatch(name):
        return "Use a short lowercase name ending in .md."
    if (DOCUMENT_DIR / name).exists():
        return "That name belongs to a bundled policy. Choose another filename."
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    (UPLOAD_DIR / name).write_text(text.strip() + "\n", encoding="utf-8")
    return None


def delete_policy(filename: str) -> str | None:
    name = filename.strip().lower()
    if not _NAME.fullmatch(name):
        return "That filename is not valid."
    path = UPLOAD_DIR / name
    if not path.exists():
        return "Only an uploaded policy can be deleted."
    path.unlink()
    return None


def reindex_policies() -> int:
    extra = []
    if UPLOAD_DIR.exists():
        for path in sorted(UPLOAD_DIR.glob("*.md")):
            extra.append((path.name, path.read_text(encoding="utf-8")))
    return ingest_policies(extra)
