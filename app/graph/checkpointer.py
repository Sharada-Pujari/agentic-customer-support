"""Conversation checkpointers.

Tests use an in-memory saver. Local runs persist to SQLite. Docker can use
PostgreSQL so an approval still resumes after the API process restarts.
The pending-action row remains the authorization record either way.
"""

import sqlite3
from pathlib import Path

from langgraph.checkpoint.memory import MemorySaver

from app.config import get_settings
from app.errors import ConfigurationError

_saver = None
_owned_connections = []


def build_checkpointer():
    global _saver
    if _saver is not None:
        return _saver
    backend = get_settings().checkpointer_backend
    if backend == "memory":
        _saver = MemorySaver()
    elif backend == "sqlite":
        _saver = _build_sqlite()
    elif backend == "postgres":
        _saver = _build_postgres()
    else:
        raise ConfigurationError(
            f"Unknown CHECKPOINTER_BACKEND '{backend}'. Use memory, sqlite, or postgres."
        )
    return _saver


def reset_checkpointer() -> None:
    global _saver
    for resource in _owned_connections:
        closer = getattr(resource, "close", None)
        if closer:
            try:
                closer()
            except Exception:
                pass
    _owned_connections.clear()
    _saver = None


def _build_sqlite():
    path = Path(get_settings().checkpoint_sqlite_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    from langgraph.checkpoint.sqlite import SqliteSaver

    connection = sqlite3.connect(str(path), check_same_thread=False)
    _owned_connections.append(connection)
    saver = SqliteSaver(connection)
    if hasattr(saver, "setup"):
        saver.setup()
    return saver


def _build_postgres():
    from langgraph.checkpoint.postgres import PostgresSaver

    url = get_settings().database_url.replace("postgresql+psycopg://", "postgresql://", 1)
    factory = PostgresSaver.from_conn_string(url)
    if hasattr(factory, "__enter__"):
        saver = factory.__enter__()
        _owned_connections.append(factory)
    else:
        saver = factory
    if hasattr(saver, "setup"):
        saver.setup()
    return saver
