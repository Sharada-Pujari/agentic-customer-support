"""Shared tool execution guard.

ORM work stays on the request thread because a SQLAlchemy session is not safe
to hand to another thread. PostgreSQL statement timeout and bounded retries
cover the reliability requirement without pretending a worker was used.
"""

import time

from sqlalchemy.exc import OperationalError

from app.config import get_settings
from app.db.context import get_current_session
from app.errors import ConfigurationError
from app.services.audit import write_tool_log


def invoke_tool(tool_name: str, agent_name: str, fn, payload: dict) -> dict:
    settings = get_settings()
    started = time.perf_counter()
    error_message = None
    try:
        result = _run_with_retries(fn, settings.tool_max_retries)
        if result.get("ok"):
            status = "success"
        elif result.get("error") in {"unauthorized", "not_found"}:
            status = "denied"
        else:
            status = "error"
            error_message = result.get("message")
    except ConfigurationError:
        raise
    except Exception as exc:
        result = {
            "ok": False,
            "error": "api_failure",
            "message": "The support service could not complete this request. Nothing was changed.",
        }
        status = "error"
        error_message = type(exc).__name__
    latency_ms = int((time.perf_counter() - started) * 1000)
    try:
        write_tool_log(
            agent_name=agent_name,
            tool_name=tool_name,
            status=status,
            payload=payload,
            result=result,
            latency_ms=latency_ms,
            error_message=error_message,
            session=get_current_session(),
        )
    except Exception:
        # A logging failure must not be reported as a successful side effect.
        if result.get("ok"):
            result = {
                "ok": False,
                "error": "api_failure",
                "message": "The action could not be recorded, so it was not confirmed.",
            }
    return result


def _run_with_retries(fn, retries: int) -> dict:
    attempt = 0
    while True:
        try:
            session = get_current_session()
            with session.begin_nested():
                return fn()
        except OperationalError:
            attempt += 1
            if attempt > retries:
                raise
