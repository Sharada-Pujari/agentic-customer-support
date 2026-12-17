from fastapi import APIRouter, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.config import get_settings

router = APIRouter(tags=["health"])


@router.get("/health")
def health(session: Session = Depends(get_db)) -> dict:
    settings = get_settings()
    database = "ok"
    try:
        session.execute(text("SELECT 1"))
    except Exception:
        database = "unavailable"
    status = "ok" if database == "ok" else "degraded"
    return {
        "status": status,
        "database": database,
        "llm_backend": settings.llm_backend,
        "llm_configured": settings.llm_ready,
        "embedding_backend": settings.embedding_backend,
        "embeddings_configured": settings.embeddings_ready,
        "checkpointer": settings.checkpointer_backend,
    }
