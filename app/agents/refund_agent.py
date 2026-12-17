"""Refund and cancellation agent.

This agent checks the business rules and, when they pass, stores a pending
action. It does not file the refund or cancel the order. That happens in the
execute step only after a verified approval event.
"""

from app.agents.state import append_trace, mark_completed
from app.db.context import get_current_session
from app.services.audit import write_tool_log
from app.services.support import (
    check_cancellation_eligibility,
    check_refund_eligibility,
    create_pending_action,
)


def run_refund_agent(state: dict) -> dict:
    session = get_current_session()
    customer_id = state["customer_id"]
    order_id = state.get("order_id")
    intent = state.get("intent")
    action_type = "cancel" if intent == "cancellation" else "refund"
    if not order_id:
        eligibility = {
            "ok": False,
            "eligible": False,
            "error": "missing_order_id",
            "message": "Which order should I use? Order IDs look like ORD-1001.",
            "reasons": [],
        }
        return _finish(state, eligibility, None, "An order ID is required before eligibility can be checked.")

    if action_type == "cancel":
        eligibility = check_cancellation_eligibility(session, order_id, customer_id)
    else:
        eligibility = check_refund_eligibility(session, order_id, customer_id)
    write_tool_log(
        agent_name="refund",
        tool_name="check_cancellation_eligibility" if action_type == "cancel" else "check_refund_eligibility",
        status="success" if eligibility.get("ok") else "error",
        payload={"order_id": order_id, "authenticated_customer_id": customer_id},
        result=eligibility,
        latency_ms=0,
        session=session,
    )
    if not eligibility.get("eligible"):
        return _finish(state, eligibility, None, eligibility.get("message") or "The request is not eligible.")

    order = eligibility.get("order") or {}
    if action_type == "cancel":
        summary = (
            f"Cancel {order_id} ({order.get('item')})? "
            "The order has not shipped. Nothing is cancelled until you approve it."
        )
    else:
        summary = (
            f"Submit a refund request for {order_id} ({order.get('item')}, {order.get('amount')})? "
            "Nothing is filed until you approve it, and no payment will be processed."
        )
    pending = create_pending_action(
        session,
        customer_id=customer_id,
        conversation_id=state["conversation_id"],
        action_type=action_type,
        order_id=order_id,
        reason=state.get("user_query") or action_type,
        summary=summary,
    )
    write_tool_log(
        agent_name="refund",
        tool_name="create_pending_action",
        status="success" if pending.get("ok", True) and pending.get("id") else "error",
        payload={"order_id": order_id, "authenticated_customer_id": customer_id, "action_type": action_type},
        result=pending,
        latency_ms=0,
        session=session,
    )
    return _finish(state, eligibility, pending if pending.get("id") else None, summary)


def _finish(state: dict, eligibility: dict, pending: dict | None, summary: str) -> dict:
    status = "needs_approval" if pending else "ineligible"
    return {
        "eligibility_result": eligibility,
        "pending_action": pending,
        "completed_agents": mark_completed(state, "refund"),
        "trace": append_trace(state, "refund", status, summary),
    }
