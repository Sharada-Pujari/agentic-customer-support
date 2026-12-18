"""Prepare the database, seed demo data, ingest policies, and serve the API."""

import logging
import os

import uvicorn

from app.config import get_settings
from app.db.init_db import seed_if_empty, upgrade_database, wait_for_database
from app.errors import ConfigurationError


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    logger = logging.getLogger("northstar")
    settings = get_settings()
    if settings.langsmith_tracing:
        if not settings.langsmith_api_key:
            logger.warning("LANGSMITH_TRACING is true but LANGSMITH_API_KEY is empty. Tracing stays off.")
        else:
            os.environ["LANGCHAIN_TRACING_V2"] = "true"
            os.environ["LANGCHAIN_API_KEY"] = settings.langsmith_api_key
            os.environ["LANGCHAIN_PROJECT"] = settings.langsmith_project
    wait_for_database()
    upgrade_database()
    seed_if_empty()
    if settings.ingest_on_startup:
        try:
            from app.rag.ingest import ingest_policies

            count = ingest_policies()
            logger.info("Ingested %s policy chunks.", count)
        except ConfigurationError as exc:
            logger.warning("%s", exc)
    port = int(os.environ.get("PORT", "8000"))
    host = os.environ.get("BIND_HOST", "0.0.0.0")
    uvicorn.run("app.main:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    main()
