"""Factual answers composed only from tool payloads.

The response model may rewrite this summary, but a later check replaces any
reply that claims a refund or cancellation the backend did not confirm.
"""

import re

_POSITIVE_CLAIMS = (
    "was submitted",
    "has been submitted",
    "request is submitted",
    "i submitted",
    "i have submitted",
    "i've submitted",
    "was cancelled",
    "has been cancelled",
    "i cancelled",
    "i have cancelled",
    "i've cancelled",
    "order is cancelled",
    "cancellation is complete",
)


def claims_unconfirmed_success(text: str) -> bool:
    lowered = (text or "").lower()
    return any(phrase in lowered for phrase in _POSITIVE_CLAIMS)


def derive_outcome(state: dict) -> str:
    if state.get("error") == "step_limit":
        return "step_limit"
    if state.get("error") == "model_error":
        return "failed"
    action = state.get("action_result") or {}
    if state.get("approval_decision") == "rejected" or action.get("status") == "rejected":
        return "rejected"
    if action.get("ok") and action.get("executed"):
        return "completed"
    if action and action.get("ok") is False:
        return "failed"
    pending = state.get("pending_action") or {}
    if pending.get("status") == "pending" and state.get("approval_decision") != "approved":
        return "awaiting_approval"
    eligibility = state.get("eligibility_result") or {}
    if eligibility:
        if eligibility.get("error") == "unauthorized":
            return "unauthorized"
        if eligibility.get("error") == "not_found":
            return "not_found"
        if eligibility.get("error") == "missing_order_id":
            return "clarification"
        if eligibility.get("eligible") is False:
            return "ineligible"
    order_result = state.get("order_result") or {}
    if order_result.get("error") == "unauthorized":
        return "unauthorized"
    if order_result.get("error") == "not_found":
        return "not_found"
    if order_result.get("error") == "missing_order_id":
        return "clarification"
    policy = state.get("policy_result") or {}
    if state.get("intent") == "policy_question" and policy and not policy.get("verified"):
        return "ungrounded"
    if state.get("intent") == "clarify":
        return "clarification"
    for result in (order_result, eligibility, policy):
        if result.get("error") == "api_failure":
            return "failed"
    ticket = state.get("ticket_result") or {}
    if ticket and not ticket.get("ok"):
        return "failed"
    if ticket.get("ok") and (ticket.get("data") or {}).get("status") == "escalated":
        return "escalated"
    if state.get("intent") == "general" and not order_result and not policy and not ticket:
        return "completed"
    return "completed"


def build_verified_summary(state: dict) -> str:
    if state.get("error") == "step_limit":
        return (
            "I stopped because this request reached the maximum number of agent steps. "
            "I did not cancel an order or submit a refund."
        )
    if state.get("error") == "model_error":
        return (
            "I could not finish planning because the language model is unavailable. "
            "I did not change any order."
        )

    lines: list[str] = []
    order_result = state.get("order_result") or {}
    if order_result:
        lines.extend(_order_lines(order_result))

    eligibility = state.get("eligibility_result") or {}
    if eligibility:
        if eligibility.get("order") and not order_result:
            lines.extend(_order_lines({"ok": True, "data": eligibility["order"]}))
        if eligibility.get("eligible"):
            lines.append("The business rules mark this request as eligible.")
        else:
            lines.append(eligibility.get("message") or "The business rules do not allow this request.")
            for reason in eligibility.get("reasons") or []:
                lines.append(f"- {reason}")

    policy = state.get("policy_result") or {}
    if policy:
        if policy.get("verified") and policy.get("chunks"):
            lines.append("I found these policy passages:")
            for chunk in policy["chunks"]:
                source = chunk.get("source", "policy")
                text = chunk.get("text", "")
                lines.append(f"- {source}: {text}")
        else:
            lines.append(
                policy.get("message")
                or "I cannot verify that from the company policy documents."
            )

    action = state.get("action_result") or {}
    pending = state.get("pending_action") or {}
    decision = state.get("approval_decision")
    if action.get("status") == "rejected" or decision == "rejected":
        lines.append(action.get("message") or "You declined the action. I did not submit it.")
    elif action.get("ok") and action.get("executed"):
        lines.append(action.get("message") or "The backend confirmed the action.")
        if action.get("reference"):
            lines.append(f"Reference: {action['reference']}.")
        if action.get("duplicate"):
            lines.append("An existing record matched this request, so nothing new was created.")
        if action.get("payment_processing") == "simulated":
            lines.append("No payment was processed. Refunds and cancellations here are simulated.")
    elif action and not action.get("ok"):
        lines.append(action.get("message") or "The action did not succeed.")
    elif pending.get("status") == "pending":
        lines.append(pending.get("summary") or "Approval is required before I can continue.")
        lines.append("Nothing has been submitted yet.")

    ticket = state.get("ticket_result") or {}
    if ticket:
        lines.append(ticket.get("message") or "I could not open a ticket.")

    if not lines:
        if state.get("intent") in {"general", None} or state.get("intent") == "clarify":
            return (
                "I can help with order status, delivery, Northstar Goods policy, refunds, "
                "and cancellations. Tell me the order ID, such as ORD-1001, when the question "
                "is about a specific order."
            )
        return "I don't have a verified result for that yet."
    return "\n".join(lines)


def _order_lines(order_result: dict) -> list[str]:
    if not order_result.get("ok"):
        return [order_result.get("message") or "I could not verify that order."]
    data = order_result.get("data") or {}
    if "orders" in data:
        orders = data["orders"]
        if not orders:
            return ["There are no orders on this account."]
        lines = ["Here are the orders on this account:"]
        for order in orders:
            lines.append(f"- {order['order_id']}: {order['item']} is {order['status']} ({order['amount']}).")
        return lines
    lines = [
        f"Order {data.get('order_id')} is {data.get('status')}. "
        f"Item: {data.get('item')}. Total: {data.get('amount')}."
    ]
    if data.get("delivery_state"):
        lines.append(f"Delivery: {data['delivery_state']}.")
    if data.get("tracking_number"):
        lines.append(f"Tracking {data['tracking_number']} with {data.get('carrier') or 'the carrier'}.")
    if data.get("delivered_at"):
        lines.append(f"Delivered at {data['delivered_at']}.")
    if data.get("destination"):
        lines.append(f"Destination: {data['destination']}.")
    return lines


def enforce_grounding(text: str, state: dict) -> str:
    """Keep customer-facing text aligned with backend evidence."""
    summary = build_verified_summary(state)
    candidate = (text or "").strip()
    if not candidate:
        return summary
    action = state.get("action_result") or {}
    confirmed = bool(action.get("ok") and action.get("executed"))
    if claims_unconfirmed_success(candidate) and not confirmed:
        return summary
    if confirmed:
        reference = str(action.get("reference") or "")
        if reference and reference not in candidate:
            return summary
    policy = state.get("policy_result") or {}
    if state.get("intent") == "policy_question" and policy and not policy.get("verified"):
        if "cannot be verified" not in candidate.lower() and "cannot verify" not in candidate.lower():
            return summary
    return candidate


_ORDER_ID_RE = re.compile(r"\bORD-\d{4}\b", re.IGNORECASE)


def extract_order_id(text: str) -> str | None:
    found = _ORDER_ID_RE.findall(text or "")
    if not found:
        return None
    return found[-1].upper()
