"""Order, refund, and ticket operations.

These functions are the only place that reads or changes customer data.
Each lookup compares the order's customer id with the authenticated customer.
A tool result never includes another customer's item, address, or amount.
"""

import re
import secrets
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Customer, Order, PendingAction, Refund, SupportTicket, TicketStatusEvent
from app.services.security import clean_text, ensure_utc, utcnow

ORDER_CODE_RE = re.compile(r"^ORD-\d{4}$")
ACTIVE_REFUND_STATUSES = ("pending", "completed")


def money(cents: int, currency: str = "USD") -> str:
    return f"{cents / 100:.2f} {currency}"


def failure(code: str, message: str, **extra) -> dict:
    payload = {"ok": False, "error": code, "message": message}
    payload.update(extra)
    return payload


def _normalize_order_code(order_id: str) -> str | None:
    if not isinstance(order_id, str):
        return None
    code = order_id.strip().upper()
    if not ORDER_CODE_RE.fullmatch(code):
        return None
    return code


def _iso(value) -> str | None:
    aware = ensure_utc(value)
    return aware.isoformat() if aware else None


def order_payload(order: Order) -> dict:
    delivery_state = {
        "placed": "Preparing to ship",
        "shipped": "In transit",
        "delivered": "Delivered",
        "cancelled": "Cancelled before delivery",
        "refund_requested": "Delivered, refund requested",
        "refunded": "Delivered, refund completed",
    }.get(order.status, order.status)
    return {
        "order_id": order.order_code,
        "status": order.status,
        "item": order.item_name,
        "amount": money(order.amount_cents, order.currency),
        "amount_cents": order.amount_cents,
        "currency": order.currency,
        "ordered_at": _iso(order.ordered_at),
        "shipped_at": _iso(order.shipped_at),
        "delivered_at": _iso(order.delivered_at),
        "cancelled_at": _iso(order.cancelled_at),
        "carrier": order.carrier,
        "tracking_number": order.tracking_number,
        "destination": order.destination,
        "delivery_state": delivery_state,
    }


def _load_order(session: Session, order_id: str, authenticated_customer_id: int):
    code = _normalize_order_code(order_id)
    if code is None:
        return None, failure("invalid_input", "Order IDs look like ORD-1001.")
    order = session.scalar(select(Order).where(Order.order_code == code))
    if order is None:
        return None, failure("not_found", f"No order with ID {code} was found.")
    if order.customer_id != authenticated_customer_id:
        # The ID is acknowledged only so the caller can tell access denial
        # from a typo. No item, price, or destination is returned.
        return None, failure("unauthorized", "You do not have access to this order.")
    return order, None


def _open_refund(session: Session, order: Order) -> Refund | None:
    return session.scalar(
        select(Refund).where(
            Refund.order_id == order.id,
            Refund.status.in_(ACTIVE_REFUND_STATUSES),
        )
    )


def get_order_details(session: Session, order_id: str, authenticated_customer_id: int) -> dict:
    order, error = _load_order(session, order_id, authenticated_customer_id)
    if error:
        return error
    return {"ok": True, "data": order_payload(order)}


def get_delivery_status(session: Session, order_id: str, authenticated_customer_id: int) -> dict:
    order, error = _load_order(session, order_id, authenticated_customer_id)
    if error:
        return error
    return {"ok": True, "data": order_payload(order)}


def get_customer_orders(session: Session, authenticated_customer_id: int) -> dict:
    customer = session.get(Customer, authenticated_customer_id)
    if customer is None:
        return failure("unauthorized", "The customer account could not be verified.")
    orders = session.scalars(
        select(Order).where(Order.customer_id == customer.id).order_by(Order.ordered_at.desc())
    ).all()
    return {"ok": True, "data": {"orders": [order_payload(order) for order in orders]}}


def check_refund_eligibility(session: Session, order_id: str, authenticated_customer_id: int) -> dict:
    order, error = _load_order(session, order_id, authenticated_customer_id)
    if error:
        return {**error, "eligible": False}
    reasons: list[str] = []
    window = get_settings().refund_window_days
    if order.status == "cancelled":
        reasons.append("Cancelled orders are not refunded through the refund request flow.")
    elif order.status == "refunded":
        reasons.append("This order already has a completed refund.")
    elif order.status == "refund_requested":
        reasons.append("A refund request is already open for this order.")
    elif order.status != "delivered":
        reasons.append("A refund can be requested only after the order is delivered.")
    delivered_at = ensure_utc(order.delivered_at)
    if order.status == "delivered":
        if delivered_at is None:
            reasons.append("The delivery time is missing, so the refund window cannot be verified.")
        else:
            age_days = (utcnow() - delivered_at).days
            if age_days > window:
                reasons.append(f"The {window}-day refund window has passed.")
    if _open_refund(session, order) is not None and order.status == "delivered":
        reasons.append("A refund request is already open or completed for this order.")
    eligible = not reasons
    payload = {
        "ok": True,
        "eligible": eligible,
        "reasons": reasons,
        "order": order_payload(order),
        "message": "The order is eligible for a refund request."
        if eligible
        else "The order is not eligible for a refund request.",
    }
    return payload


def check_cancellation_eligibility(session: Session, order_id: str, authenticated_customer_id: int) -> dict:
    order, error = _load_order(session, order_id, authenticated_customer_id)
    if error:
        return {**error, "eligible": False}
    reasons: list[str] = []
    if order.status == "cancelled":
        reasons.append("The order is already cancelled.")
    elif order.status != "placed":
        reasons.append("Only orders that have not shipped can be cancelled.")
    eligible = not reasons
    return {
        "ok": True,
        "eligible": eligible,
        "reasons": reasons,
        "order": order_payload(order),
        "message": "The order can be cancelled." if eligible else "The order cannot be cancelled.",
    }


def create_refund_request(
    session: Session,
    order_id: str,
    reason: str,
    idempotency_key: str,
    authenticated_customer_id: int,
) -> dict:
    """File a simulated refund request.

    This does not call a payment processor. Replaying the same idempotency
    key returns the original request instead of inserting another row.
    """
    key = (idempotency_key or "").strip()
    if not key or len(key) > 80:
        return failure("invalid_input", "A valid idempotency key is required.")
    reason_text = clean_text(reason or "", limit=500)
    if len(reason_text) < 3:
        return failure("invalid_input", "A short reason is required to file a refund request.")

    existing = session.scalar(select(Refund).where(Refund.idempotency_key == key))
    if existing is not None:
        if existing.customer_id != authenticated_customer_id:
            return failure("unauthorized", "You do not have access to this refund request.")
        order = session.get(Order, existing.order_id)
        return _refund_result(existing, order, duplicate=True)

    eligibility = check_refund_eligibility(session, order_id, authenticated_customer_id)
    if not eligibility.get("eligible"):
        return {
            "ok": False,
            "executed": False,
            "error": eligibility.get("error") or "ineligible",
            "message": eligibility.get("message") or "The refund request was not created.",
            "reasons": eligibility.get("reasons", []),
        }

    order, error = _load_order(session, order_id, authenticated_customer_id)
    if error:
        return {**error, "executed": False}
    refund = Refund(
        order_id=order.id,
        customer_id=authenticated_customer_id,
        reason=reason_text,
        status="pending",
        idempotency_key=key,
        amount_cents=order.amount_cents,
        currency=order.currency,
        created_at=utcnow(),
    )
    order.status = "refund_requested"
    session.add(refund)
    session.flush()
    return _refund_result(refund, order, duplicate=False)


def _refund_result(refund: Refund, order: Order | None, duplicate: bool) -> dict:
    reference = f"RFD-{refund.id}"
    code = order.order_code if order is not None else "the order"
    return {
        "ok": True,
        "executed": True,
        "duplicate": duplicate,
        "action_type": "refund",
        "reference": reference,
        "order_id": code,
        "status": refund.status,
        "amount": money(refund.amount_cents, refund.currency),
        "payment_processing": "simulated",
        "money_moved": False,
        "message": (
            f"Refund request {reference} is already on file for {code}."
            if duplicate
            else f"Refund request {reference} was submitted for {code}."
        ),
    }


def cancel_order(
    session: Session,
    order_id: str,
    idempotency_key: str,
    authenticated_customer_id: int,
) -> dict:
    key = (idempotency_key or "").strip()
    if not key or len(key) > 80:
        return failure("invalid_input", "A valid idempotency key is required.")
    order, error = _load_order(session, order_id, authenticated_customer_id)
    if error:
        return {**error, "executed": False}
    if order.cancellation_idempotency_key == key or (
        order.status == "cancelled" and order.cancellation_idempotency_key
    ):
        return _cancel_result(order, duplicate=True)
    if order.status == "cancelled":
        return _cancel_result(order, duplicate=True)
    eligibility = check_cancellation_eligibility(session, order.order_code, authenticated_customer_id)
    if not eligibility.get("eligible"):
        return {
            "ok": False,
            "executed": False,
            "error": "ineligible",
            "message": eligibility.get("message") or "The order was not cancelled.",
            "reasons": eligibility.get("reasons", []),
        }
    order.status = "cancelled"
    order.cancelled_at = utcnow()
    order.cancellation_idempotency_key = key
    session.flush()
    return _cancel_result(order, duplicate=False)


def _cancel_result(order: Order, duplicate: bool) -> dict:
    return {
        "ok": True,
        "executed": True,
        "duplicate": duplicate,
        "action_type": "cancel",
        "reference": order.order_code,
        "order_id": order.order_code,
        "status": order.status,
        "payment_processing": "simulated",
        "money_moved": False,
        "message": (
            f"Order {order.order_code} is already cancelled."
            if duplicate
            else f"Order {order.order_code} was cancelled."
        ),
    }


TICKET_STATUSES = (
    "open",
    "in_progress",
    "waiting_for_customer",
    "escalated",
    "resolved",
    "closed",
)
OPEN_TICKET_STATUSES = ("open", "in_progress", "waiting_for_customer", "escalated")


def _linked_order_code(session: Session, customer_id: int, *candidates: str | None) -> str | None:
    for candidate in candidates:
        if not candidate:
            continue
        match = re.search(r"ORD-\d{4}", str(candidate).upper())
        if match is None:
            continue
        owned = session.scalar(
            select(Order).where(Order.order_code == match.group(0), Order.customer_id == customer_id)
        )
        if owned is not None:
            return owned.order_code
    return None


def _ticket_payload(ticket: SupportTicket, *, duplicate: bool = False) -> dict:
    state = ticket.status.replace("_", " ")
    return {
        "ok": True,
        "duplicate": duplicate,
        "data": {
            "ticket_id": ticket.id,
            "status": ticket.status,
            "order_id": ticket.order_code,
            "conversation_id": ticket.conversation_id,
        },
        "message": f"Support ticket TCK-{ticket.id} is {state}.",
        "reference": f"TCK-{ticket.id}",
    }


def record_status_event(
    session: Session,
    ticket: SupportTicket,
    message: str,
    actor_id: int | None = None,
) -> None:
    session.add(
        TicketStatusEvent(
            ticket_id=ticket.id,
            actor_id=actor_id,
            status=ticket.status,
            message=clean_text(message, limit=500),
            created_at=utcnow(),
        )
    )
    session.flush()


def create_support_ticket(
    session: Session,
    customer_id: int,
    query: str,
    conversation_id: str | None = None,
    order_code: str | None = None,
    status: str = "open",
    priority: str = "normal",
) -> dict:
    customer = session.get(Customer, customer_id)
    if customer is None:
        return failure("unauthorized", "The customer account could not be verified.")
    body = clean_text(query or "", limit=4000)
    if len(body) < 3:
        return failure("invalid_input", "A ticket needs a short description.")
    if status not in TICKET_STATUSES:
        return failure("invalid_input", "Choose a valid ticket status.")
    if priority not in {"low", "normal", "high"}:
        return failure("invalid_input", "Choose a valid priority.")
    if conversation_id:
        existing = session.scalar(
            select(SupportTicket)
            .where(
                SupportTicket.customer_id == customer.id,
                SupportTicket.conversation_id == conversation_id,
                SupportTicket.status.in_(OPEN_TICKET_STATUSES),
            )
            .order_by(SupportTicket.id.desc())
        )
        if existing is not None:
            linked = _linked_order_code(session, customer.id, order_code, body)
            if linked and not existing.order_code:
                existing.order_code = linked
            return _ticket_payload(existing, duplicate=True)
    subject = clean_text(body.splitlines()[0], limit=120) or "Support request"
    ticket = SupportTicket(
        customer_id=customer.id,
        conversation_id=conversation_id,
        order_code=_linked_order_code(session, customer.id, order_code, body),
        subject=subject,
        body=body,
        priority=priority,
        status=status,
        created_at=utcnow(),
    )
    session.add(ticket)
    session.flush()
    record_status_event(session, ticket, _ticket_payload(ticket)["message"])
    return _ticket_payload(ticket)


def create_demo_order(
    session: Session,
    customer_id: int,
    item_name: str,
    amount_cents: int,
    status: str = "placed",
) -> dict:
    """Add one seeded-style order for an existing customer. Customers cannot call this."""
    if status not in {"placed", "shipped", "delivered"}:
        return failure("invalid_input", "A demo order can be placed, shipped, or delivered.")
    if not isinstance(amount_cents, int) or amount_cents < 1:
        return failure("invalid_input", "Enter an amount in cents.")
    owner = session.get(Customer, customer_id)
    if owner is None or owner.role != "customer" or not owner.is_active:
        return failure("not_found", "Choose an active customer account.")
    item = clean_text(item_name, limit=160)
    if len(item) < 2:
        return failure("invalid_input", "An item name is required.")
    code = None
    for _ in range(12):
        candidate = f"ORD-{8000 + secrets.randbelow(1000)}"
        taken = session.scalar(select(Order.id).where(Order.order_code == candidate))
        if taken is None:
            code = candidate
            break
    if code is None:
        return failure("api_failure", "Could not assign an order id.")
    now = utcnow()
    order = Order(
        order_code=code,
        customer_id=owner.id,
        item_name=item,
        amount_cents=amount_cents,
        currency="USD",
        status=status,
        destination="Demo",
        ordered_at=now,
        shipped_at=now if status in {"shipped", "delivered"} else None,
        delivered_at=now if status == "delivered" else None,
    )
    session.add(order)
    session.flush()
    return {"ok": True, "data": order_payload(order)}


def escalate_unresolved(
    session: Session,
    *,
    customer_id: int,
    conversation_id: str,
    query: str,
    order_code: str | None,
    reason: str,
) -> dict:
    """Open one escalated ticket when the agents could not finish the request."""
    detail = clean_text(reason, limit=500) or "The request needs a person."
    text = f"{detail}\n{query}".strip()
    return create_support_ticket(
        session,
        customer_id,
        text,
        conversation_id,
        order_code=order_code,
        status="escalated",
        priority="high",
    )


def create_pending_action(
    session: Session,
    *,
    customer_id: int,
    conversation_id: str,
    action_type: str,
    order_id: str,
    reason: str,
    summary: str,
) -> dict:
    if action_type not in {"refund", "cancel"}:
        return failure("invalid_input", "Unsupported sensitive action.")
    order, error = _load_order(session, order_id, customer_id)
    if error:
        return error
    key = f"{action_type}:{order.order_code}:{uuid4().hex}"[:80]
    row = PendingAction(
        conversation_id=conversation_id,
        customer_id=customer_id,
        action_type=action_type,
        order_code=order.order_code,
        reason=clean_text(reason, 500),
        summary=clean_text(summary, 1000),
        idempotency_key=key,
        status="pending",
        created_at=utcnow(),
    )
    session.add(row)
    session.flush()
    return _pending_payload(row)


def _pending_payload(row: PendingAction) -> dict:
    return {
        "ok": True,
        "id": row.id,
        "action_type": row.action_type,
        "order_id": row.order_code,
        "reason": row.reason,
        "summary": row.summary,
        "idempotency_key": row.idempotency_key,
        "status": row.status,
        "result": row.result_json,
    }


def get_pending_action(session: Session, action_id: int, customer_id: int) -> PendingAction | None:
    row = session.get(PendingAction, action_id)
    if row is None or row.customer_id != customer_id:
        return None
    return row


def apply_approval_decision(
    session: Session,
    *,
    action_id: int,
    customer_id: int,
    decision: str,
) -> dict:
    """Apply a verified approval event exactly once.

    The status change is conditional. Two overlapping approvals cannot both
    observe ``pending`` and both perform the side effect. The refund and
    cancel tools also deduplicate on the stored idempotency key.
    """
    if decision not in {"approved", "rejected"}:
        return failure("invalid_input", "Decision must be approved or rejected.")

    row = get_pending_action(session, action_id, customer_id)
    if row is None:
        return failure("not_found", "That pending action was not found.")

    if row.status in {"executed", "rejected", "failed"}:
        stored = dict(row.result_json or {})
        stored.setdefault("ok", row.status == "executed")
        stored["duplicate"] = True
        stored["status"] = row.status
        stored.setdefault("executed", row.status == "executed")
        stored.setdefault("message", f"This action is already {row.status}.")
        return stored

    if decision == "rejected":
        changed = session.execute(
            update(PendingAction)
            .where(
                PendingAction.id == row.id,
                PendingAction.customer_id == customer_id,
                PendingAction.status.in_(("pending", "executing")),
            )
            .values(status="rejected", resolved_at=utcnow(), result_json={"ok": True, "executed": False, "status": "rejected"})
        )
        if changed.rowcount != 1:
            session.refresh(row)
            return apply_approval_decision(session, action_id=action_id, customer_id=customer_id, decision=decision)
        session.flush()
        return {
            "ok": True,
            "executed": False,
            "duplicate": False,
            "status": "rejected",
            "action_type": row.action_type,
            "order_id": row.order_code,
            "message": f"The {row.action_type} for {row.order_code} was declined. Nothing was changed.",
        }

    changed = session.execute(
        update(PendingAction)
        .where(
            PendingAction.id == row.id,
            PendingAction.customer_id == customer_id,
            PendingAction.status == "pending",
        )
        .values(status="executing")
    )
    if changed.rowcount != 1:
        session.refresh(row)
        if row.status == "executing":
            pass
        else:
            return apply_approval_decision(session, action_id=action_id, customer_id=customer_id, decision=decision)
    session.flush()
    session.refresh(row)

    if row.action_type == "refund":
        result = create_refund_request(
            session,
            row.order_code,
            row.reason,
            row.idempotency_key,
            customer_id,
        )
    elif row.action_type == "cancel":
        result = cancel_order(session, row.order_code, row.idempotency_key, customer_id)
    else:
        result = failure("invalid_input", "Unsupported sensitive action.")

    final_status = "executed" if result.get("ok") and result.get("executed") else "failed"
    row.status = final_status
    row.result_json = result
    row.resolved_at = utcnow()
    session.flush()
    result["status"] = final_status
    return result
