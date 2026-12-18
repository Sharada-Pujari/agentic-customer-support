"""Chat orchestration over the compiled LangGraph workflow."""

from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.context import reset_current_session, set_current_session
from app.db.models import Conversation, Customer, Message, PendingAction
from app.graph.workflow import new_turn_input
from app.services.audit import persist_trace_steps, record_workflow_event, write_tool_log
from app.services.grounding import build_verified_summary, derive_outcome
from app.services.security import clean_text, utcnow
from app.services.support import (
    apply_approval_decision,
    escalate_unresolved,
    get_order_details,
    get_pending_action,
)


def thread_config(conversation_id: str) -> dict:
    steps = get_settings().max_agent_steps
    return {
        "configurable": {"thread_id": conversation_id},
        "recursion_limit": max(steps * 4 + 8, 12),
    }


def read_interrupt(graph, config: dict):
    try:
        snapshot = graph.get_state(config)
    except Exception:
        return None
    interrupts = getattr(snapshot, "interrupts", None) or ()
    if interrupts:
        first = interrupts[0]
        return getattr(first, "value", first)
    for task in getattr(snapshot, "tasks", ()) or ():
        task_interrupts = getattr(task, "interrupts", None) or ()
        if task_interrupts:
            first = task_interrupts[0]
            return getattr(first, "value", first)
    return None


def list_conversations(session: Session, customer: Customer) -> list[dict]:
    rows = session.scalars(
        select(Conversation)
        .where(Conversation.customer_id == customer.id)
        .order_by(Conversation.updated_at.desc())
    ).all()
    return [
        {
            "id": row.id,
            "title": row.title,
            "updated_at": row.updated_at.isoformat() if row.updated_at else None,
        }
        for row in rows
    ]


def list_messages(session: Session, customer: Customer, conversation_id: str) -> list[dict] | None:
    conversation = _owned_conversation(session, customer, conversation_id)
    if conversation is None:
        return None
    rows = session.scalars(
        select(Message).where(Message.conversation_id == conversation.id).order_by(Message.id.asc())
    ).all()
    return [
        {
            "id": row.id,
            "role": row.role,
            "content": row.content,
            "metadata": row.metadata_json,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]


def submit_message(session: Session, customer: Customer, message: str, conversation_id: str | None, graph) -> dict:
    text = clean_text(message)
    if not text:
        return {"ok": False, "error": "invalid_input", "message": "A message is required."}
    if conversation_id:
        conversation = _owned_conversation(session, customer, conversation_id)
        if conversation is None:
            return {"ok": False, "error": "not_found", "message": "That conversation was not found."}
    else:
        conversation = Conversation(
            id=str(uuid4()),
            customer_id=customer.id,
            title=text[:80],
            created_at=utcnow(),
            updated_at=utcnow(),
        )
        session.add(conversation)
        session.flush()

    config = thread_config(conversation.id)
    pending_interrupt = read_interrupt(graph, config)
    if pending_interrupt:
        pending = _latest_pending(session, conversation.id, customer.id)
        session.commit()
        return _payload(
            conversation,
            "A sensitive action is still waiting for your approval. Use the approval buttons. "
            "A chat message cannot approve it.",
            "awaiting_approval",
            pending=pending,
            trace=[],
            sources=[],
            action_result=None,
            intent=None,
            order=None,
        )

    session.add(
        Message(
            conversation_id=conversation.id,
            role="user",
            content=text,
            created_at=utcnow(),
        )
    )
    session.info["conversation_id"] = conversation.id
    session.info["customer_id"] = customer.id
    token = set_current_session(session)
    try:
        graph.invoke(new_turn_input(customer.id, conversation.id, text), config)
    finally:
        reset_current_session(token)

    snapshot = graph.get_state(config)
    values = dict(snapshot.values or {})
    final = values.get("final_response") or build_verified_summary(values)
    outcome = values.get("workflow_outcome") or derive_outcome(values)
    pending = values.get("pending_action") if outcome == "awaiting_approval" else None
    if pending and not pending.get("id"):
        pending = _latest_pending(session, conversation.id, customer.id)
    final, outcome = _finish_turn(session, conversation, customer, final, outcome, values, pending, text)
    session.commit()
    return _payload(
        conversation,
        final,
        outcome,
        pending=pending,
        trace=values.get("trace") or [],
        sources=values.get("sources") or [],
        action_result=values.get("action_result"),
        intent=values.get("intent"),
        order=_order_card(values),
    )


def resolve_approval(session: Session, customer: Customer, action_id: int, decision: str, graph) -> dict:
    row = get_pending_action(session, action_id, customer.id)
    if row is None:
        return {"ok": False, "error": "not_found", "message": "That pending action was not found."}
    if decision not in {"approved", "rejected"}:
        return {"ok": False, "error": "invalid_input", "message": "Decision must be approved or rejected."}

    conversation = _owned_conversation(session, customer, row.conversation_id)
    if conversation is None:
        return {"ok": False, "error": "not_found", "message": "That conversation was not found."}
    config = thread_config(conversation.id)
    interrupt_value = read_interrupt(graph, config)
    session.info["conversation_id"] = conversation.id
    session.info["customer_id"] = customer.id
    token = set_current_session(session)
    try:
        if interrupt_value:
            if str(interrupt_value.get("pending_action_id")) != str(row.id):
                return {
                    "ok": False,
                    "error": "conflict",
                    "message": "The waiting approval does not match this action.",
                }
            from langgraph.types import Command

            graph.invoke(
                Command(
                    resume={
                        "decision": decision,
                        "customer_id": customer.id,
                        "pending_action_id": row.id,
                    }
                ),
                config,
            )
            values = dict(graph.get_state(config).values or {})
            final = values.get("final_response") or build_verified_summary(values)
            outcome = values.get("workflow_outcome") or derive_outcome(values)
            action_result = values.get("action_result")
            trace = values.get("trace") or []
            sources = values.get("sources") or []
            intent = values.get("intent")
        else:
            action_result = apply_approval_decision(
                session,
                action_id=row.id,
                customer_id=customer.id,
                decision=decision,
            )
            values = {
                "action_result": action_result,
                "approval_decision": decision,
                "intent": "cancellation" if row.action_type == "cancel" else "refund",
                "user_query": row.reason,
            }
            final = build_verified_summary(values)
            outcome = derive_outcome(values)
            trace = []
            sources = []
            intent = values["intent"]
    finally:
        reset_current_session(token)

    pending = None
    final, outcome = _finish_turn(session, conversation, customer, final, outcome, values, pending, row.reason)
    session.commit()
    return _payload(
        conversation,
        final,
        outcome,
        pending=None,
        trace=trace,
        sources=sources,
        action_result=action_result,
        intent=intent,
        order=_order_after_decision(session, customer.id, action_result, values),
    )


def _finish_turn(session, conversation, customer, final, outcome, values, pending, user_text) -> tuple[str, str]:
    notice = _escalate_if_needed(session, customer, conversation, values, outcome, user_text)
    if notice and notice not in (final or ""):
        final = f"{final}\n{notice}".strip()
    _persist_assistant(session, conversation, customer, final, outcome, values, pending)
    persist_trace_steps(session, conversation.id, customer.id, values.get("trace") or [])
    return final, outcome


def _escalate_if_needed(session, customer, conversation, values, outcome, user_text) -> str | None:
    ticket = values.get("ticket_result") or {}
    if ticket.get("ok"):
        return None
    if outcome not in {"failed", "step_limit", "ungrounded"}:
        return None
    data = (values.get("order_result") or {}).get("data") or {}
    order = values.get("order_id")
    if not isinstance(order, str) and isinstance(data, dict):
        order = data.get("order_id")
    reason = {
        "failed": "The support service could not complete this request.",
        "step_limit": "The request reached the maximum number of agent steps.",
        "ungrounded": "The request could not be verified from company policy.",
    }[outcome]
    result = escalate_unresolved(
        session,
        customer_id=customer.id,
        conversation_id=conversation.id,
        query=user_text or "",
        order_code=order if isinstance(order, str) else None,
        reason=reason,
    )
    values["ticket_result"] = result
    write_tool_log(
        agent_name="ticket",
        tool_name="create_support_ticket",
        status="success" if result.get("ok") else "error",
        payload={
            "customer_id": customer.id,
            "conversation_id": conversation.id,
            "order_code": order if isinstance(order, str) else None,
        },
        result=result,
        latency_ms=0,
        error_message=None if result.get("ok") else result.get("message"),
        session=session,
    )
    return result.get("message") if result.get("ok") else None


def _persist_assistant(session, conversation, customer, final, outcome, values, pending) -> None:
    session.add(
        Message(
            conversation_id=conversation.id,
            role="assistant",
            content=final,
            metadata_json={
                "outcome": outcome,
                "intent": values.get("intent"),
                "sources": values.get("sources") or [],
                "pending_action_id": (pending or {}).get("id"),
            },
            created_at=utcnow(),
        )
    )
    record_workflow_event(
        session,
        conversation_id=conversation.id,
        customer_id=customer.id,
        intent=values.get("intent"),
        outcome=outcome,
    )
    conversation.updated_at = utcnow()


def _owned_conversation(session: Session, customer: Customer, conversation_id: str) -> Conversation | None:
    conversation = session.get(Conversation, conversation_id)
    if conversation is None or conversation.customer_id != customer.id:
        return None
    return conversation


def _latest_pending(session: Session, conversation_id: str, customer_id: int) -> dict | None:
    row = session.scalar(
        select(PendingAction)
        .where(
            PendingAction.conversation_id == conversation_id,
            PendingAction.customer_id == customer_id,
            PendingAction.status == "pending",
        )
        .order_by(PendingAction.id.desc())
    )
    if row is None:
        return None
    return {
        "id": row.id,
        "action_type": row.action_type,
        "order_id": row.order_code,
        "summary": row.summary,
        "status": row.status,
        "idempotency_key": row.idempotency_key,
    }


def _order_after_decision(session: Session, customer_id: int, action_result: dict | None, values: dict) -> dict | None:
    """Read the order again so the screen shows the status after the decision."""
    order_id = (action_result or {}).get("order_id")
    if not order_id:
        card = _order_card(values)
        order_id = (card or {}).get("order_id")
    if not order_id:
        return _order_card(values)
    current = get_order_details(session, order_id, customer_id)
    if current.get("ok"):
        return current["data"]
    return _order_card(values)


def _order_card(values: dict) -> dict | None:
    order_result = values.get("order_result") or {}
    data = order_result.get("data") if order_result.get("ok") else None
    if isinstance(data, dict) and data.get("order_id"):
        return data
    eligibility = values.get("eligibility_result") or {}
    order = eligibility.get("order")
    if isinstance(order, dict) and order.get("order_id"):
        return order
    return None


def _payload(conversation, response, outcome, pending, trace, sources, action_result, intent, order) -> dict:
    return {
        "ok": True,
        "conversation_id": conversation.id,
        "response": response,
        "outcome": outcome,
        "intent": intent,
        "pending_action": pending,
        "action_result": action_result,
        "sources": sources,
        "trace": trace,
        "order": order,
    }
