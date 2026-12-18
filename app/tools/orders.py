"""Backend tools. Agents call these functions; the model cannot call them directly."""

from sqlalchemy.orm import Session

from app.db.context import get_current_session
from app.services import support as support_service
from app.tools.runtime import invoke_tool


def _session(session: Session | None) -> Session:
    return session or get_current_session()


def get_order_details(order_id: str, authenticated_customer_id: int, session: Session | None = None) -> dict:
    db = _session(session)
    return invoke_tool(
        "get_order_details",
        "order",
        lambda: support_service.get_order_details(db, order_id, authenticated_customer_id),
        {"order_id": order_id, "authenticated_customer_id": authenticated_customer_id},
    )


def get_delivery_status(order_id: str, authenticated_customer_id: int, session: Session | None = None) -> dict:
    db = _session(session)
    return invoke_tool(
        "get_delivery_status",
        "order",
        lambda: support_service.get_delivery_status(db, order_id, authenticated_customer_id),
        {"order_id": order_id, "authenticated_customer_id": authenticated_customer_id},
    )


def get_customer_orders(authenticated_customer_id: int, session: Session | None = None) -> dict:
    db = _session(session)
    return invoke_tool(
        "get_customer_orders",
        "order",
        lambda: support_service.get_customer_orders(db, authenticated_customer_id),
        {"authenticated_customer_id": authenticated_customer_id},
    )


def check_refund_eligibility(order_id: str, authenticated_customer_id: int, session: Session | None = None) -> dict:
    db = _session(session)
    return invoke_tool(
        "check_refund_eligibility",
        "refund",
        lambda: support_service.check_refund_eligibility(db, order_id, authenticated_customer_id),
        {"order_id": order_id, "authenticated_customer_id": authenticated_customer_id},
    )


def check_cancellation_eligibility(
    order_id: str, authenticated_customer_id: int, session: Session | None = None
) -> dict:
    db = _session(session)
    return invoke_tool(
        "check_cancellation_eligibility",
        "refund",
        lambda: support_service.check_cancellation_eligibility(db, order_id, authenticated_customer_id),
        {"order_id": order_id, "authenticated_customer_id": authenticated_customer_id},
    )


def create_refund_request(
    order_id: str,
    reason: str,
    idempotency_key: str,
    authenticated_customer_id: int,
    session: Session | None = None,
) -> dict:
    db = _session(session)
    return invoke_tool(
        "create_refund_request",
        "refund",
        lambda: support_service.create_refund_request(
            db, order_id, reason, idempotency_key, authenticated_customer_id
        ),
        {
            "order_id": order_id,
            "reason": reason,
            "idempotency_key": idempotency_key,
            "authenticated_customer_id": authenticated_customer_id,
        },
    )


def cancel_order(
    order_id: str,
    idempotency_key: str,
    authenticated_customer_id: int,
    session: Session | None = None,
) -> dict:
    db = _session(session)
    return invoke_tool(
        "cancel_order",
        "refund",
        lambda: support_service.cancel_order(db, order_id, idempotency_key, authenticated_customer_id),
        {
            "order_id": order_id,
            "idempotency_key": idempotency_key,
            "authenticated_customer_id": authenticated_customer_id,
        },
    )


def create_support_ticket(
    customer_id: int,
    query: str,
    conversation_id: str | None = None,
    session: Session | None = None,
    order_code: str | None = None,
    status: str = "open",
    priority: str = "normal",
) -> dict:
    db = _session(session)
    return invoke_tool(
        "create_support_ticket",
        "ticket",
        lambda: support_service.create_support_ticket(
            db,
            customer_id,
            query,
            conversation_id,
            order_code=order_code,
            status=status,
            priority=priority,
        ),
        {
            "customer_id": customer_id,
            "query": query,
            "conversation_id": conversation_id,
            "order_code": order_code,
        },
    )
