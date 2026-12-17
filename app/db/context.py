"""Bind one database session to the agent step that is currently running.

Graph state is checkpointed and must stay serializable, so the SQLAlchemy
session is kept in a context variable instead of inside LangGraph state.
"""

from contextvars import ContextVar, Token

from sqlalchemy.orm import Session

_current_session: ContextVar[Session | None] = ContextVar("support_db_session", default=None)


def set_current_session(session: Session) -> Token:
    return _current_session.set(session)


def reset_current_session(token: Token) -> None:
    _current_session.reset(token)


def get_current_session() -> Session:
    session = _current_session.get()
    if session is None:
        raise RuntimeError("No database session is bound to this workflow step.")
    return session
