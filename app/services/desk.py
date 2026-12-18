"""Role-scoped ticket, account, and monitoring queries.

Application roles are customer, support_agent, and admin. AI agent names in
the execution log are a separate concept and are never used as a login role.
"""

from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db.models import (
    AgentExecutionLog,
    Conversation,
    Customer,
    Message,
    Order,
    Refund,
    SupportTicket,
    TicketNote,
    TicketStatusEvent,
    WorkflowEvent,
)
from app.services.security import clean_text, ensure_utc, utcnow
from app.services.support import order_payload

TICKET_STATUSES = (
    "open",
    "in_progress",
    "waiting_for_customer",
    "escalated",
    "resolved",
    "closed",
)
PRIORITIES = ("low", "normal", "high")
OPEN_STATUSES = ("open", "in_progress", "waiting_for_customer", "escalated")
STATUS_TRANSITIONS = {
    "open": {"in_progress", "waiting_for_customer", "escalated", "resolved"},
    "in_progress": {"waiting_for_customer", "escalated", "resolved"},
    "waiting_for_customer": {"in_progress", "escalated", "resolved"},
    "escalated": {"in_progress", "waiting_for_customer", "resolved"},
    "resolved": {"closed", "in_progress"},
    "closed": {"in_progress"},
}
STATUS_LABELS = {
    "open": "Open",
    "in_progress": "In progress",
    "waiting_for_customer": "Waiting for customer",
    "escalated": "Escalated",
    "resolved": "Resolved",
    "closed": "Closed",
}


def _iso(value) -> str | None:
    aware = ensure_utc(value)
    return aware.isoformat() if aware else None


def can_view_ticket(actor: Customer, ticket: SupportTicket) -> bool:
    if actor.role == "admin":
        return True
    if actor.role == "customer":
        return ticket.customer_id == actor.id
    if actor.role != "support_agent":
        return False
    if ticket.assignee_id == actor.id:
        return True
    return ticket.assignee_id is None and ticket.status in {"open", "escalated"}


def ticket_brief(ticket: SupportTicket, session: Session | None = None) -> dict:
    assignee = None
    if session is not None and ticket.assignee_id:
        person = session.get(Customer, ticket.assignee_id)
        if person is not None:
            assignee = person.full_name
    return {
        "id": ticket.id,
        "reference": f"TCK-{ticket.id}",
        "subject": ticket.subject,
        "status": ticket.status,
        "priority": ticket.priority,
        "order_id": ticket.order_code,
        "assignee": assignee,
        "created_at": _iso(ticket.created_at),
    }


def _messages(session: Session, conversation_id: str | None) -> list[dict]:
    if not conversation_id:
        return []
    rows = session.scalars(
        select(Message).where(Message.conversation_id == conversation_id).order_by(Message.id.asc())
    ).all()
    return [
        {"role": row.role, "content": row.content, "created_at": _iso(row.created_at)}
        for row in rows
    ]


def _notes(session: Session, ticket_id: int) -> list[dict]:
    rows = session.scalars(
        select(TicketNote).where(TicketNote.ticket_id == ticket_id).order_by(TicketNote.id.asc())
    ).all()
    notes = []
    for row in rows:
        author = session.get(Customer, row.author_id)
        notes.append(
            {
                "id": row.id,
                "author": author.full_name if author else "Staff",
                "body": row.body,
                "created_at": _iso(row.created_at),
            }
        )
    return notes


def _trace(session: Session, conversation_id: str | None) -> list[dict]:
    if not conversation_id:
        return []
    rows = session.scalars(
        select(AgentExecutionLog)
        .where(AgentExecutionLog.conversation_id == conversation_id)
        .order_by(AgentExecutionLog.id.asc())
    ).all()
    steps = []
    for row in rows:
        output = row.output_json or {}
        summary = output.get("summary") or output.get("message")
        steps.append(
            {
                "agent": row.agent_name,
                "tool": row.tool_name,
                "status": row.status,
                "summary": summary if isinstance(summary, str) else None,
                "error": row.error_message,
                "created_at": _iso(row.created_at),
            }
        )
    return steps


def _updates(session: Session, ticket_id: int) -> list[dict]:
    rows = session.scalars(
        select(TicketStatusEvent)
        .where(TicketStatusEvent.ticket_id == ticket_id)
        .order_by(TicketStatusEvent.id.asc())
    ).all()
    return [
        {"status": row.status, "message": row.message, "created_at": _iso(row.created_at)}
        for row in rows
    ]


def customer_tickets(session: Session, customer: Customer) -> list[dict]:
    rows = session.scalars(
        select(SupportTicket)
        .where(SupportTicket.customer_id == customer.id)
        .order_by(SupportTicket.id.desc())
    ).all()
    return [ticket_brief(row, session) for row in rows]


def customer_overview(session: Session, customer: Customer) -> dict:
    def count_orders(*statuses: str) -> int:
        statement = select(func.count()).select_from(Order).where(Order.customer_id == customer.id)
        if statuses:
            statement = statement.where(Order.status.in_(statuses))
        return int(session.scalar(statement) or 0)

    refunds = int(
        session.scalar(
            select(func.count())
            .select_from(Refund)
            .where(Refund.customer_id == customer.id, Refund.status == "pending")
        )
        or 0
    )
    open_tickets = int(
        session.scalar(
            select(func.count())
            .select_from(SupportTicket)
            .where(SupportTicket.customer_id == customer.id, SupportTicket.status.in_(OPEN_STATUSES))
        )
        or 0
    )
    conversations = session.scalars(
        select(Conversation)
        .where(Conversation.customer_id == customer.id)
        .order_by(Conversation.updated_at.desc())
        .limit(5)
    ).all()
    return {
        "orders_total": count_orders(),
        "orders_active": count_orders("placed", "shipped"),
        "refunds_pending": refunds,
        "tickets_open": open_tickets,
        "recent_conversations": [
            {"id": row.id, "title": row.title, "updated_at": _iso(row.updated_at)} for row in conversations
        ],
    }


def visible_tickets(session: Session, actor: Customer, view: str) -> list[SupportTicket]:
    statement = select(SupportTicket).order_by(SupportTicket.id.desc())
    if actor.role == "support_agent":
        permitted = or_(
            SupportTicket.assignee_id == actor.id,
            (SupportTicket.assignee_id.is_(None)) & (SupportTicket.status.in_(("open", "escalated"))),
        )
        statement = statement.where(permitted)
        if view == "assigned":
            statement = statement.where(SupportTicket.assignee_id == actor.id)
        elif view == "escalated":
            statement = statement.where(SupportTicket.status == "escalated")
        elif view == "conversations":
            statement = statement.where(SupportTicket.conversation_id.is_not(None))
    elif actor.role != "admin":
        statement = statement.where(SupportTicket.customer_id == actor.id)
    elif view == "escalated":
        statement = statement.where(SupportTicket.status == "escalated")
    return list(session.scalars(statement).all())


def agent_summary(session: Session, actor: Customer) -> dict:
    rows = visible_tickets(session, actor, "permitted")
    assigned = [row for row in rows if row.assignee_id == actor.id]

    def tally(items, *statuses: str) -> int:
        return sum(1 for row in items if row.status in statuses)

    return {
        "assigned": len(assigned),
        "open": tally(rows, "open"),
        "pending": tally(assigned, "waiting_for_customer", "in_progress"),
        "escalated": tally(rows, "escalated"),
        "resolved": tally(assigned, "resolved", "closed"),
    }


def ticket_for_actor(session: Session, actor: Customer, ticket_id: int) -> SupportTicket | None:
    ticket = session.get(SupportTicket, ticket_id)
    if ticket is None or not can_view_ticket(actor, ticket):
        return None
    return ticket


def ticket_detail(session: Session, actor: Customer, ticket: SupportTicket) -> dict:
    payload = ticket_brief(ticket, session)
    payload["body"] = ticket.body
    owner = session.get(Customer, ticket.customer_id)
    payload["customer"] = {"full_name": owner.full_name, "email": owner.email} if owner else None
    order = None
    if ticket.order_code:
        order = session.scalar(
            select(Order).where(Order.order_code == ticket.order_code, Order.customer_id == ticket.customer_id)
        )
    payload["order"] = order_payload(order) if order else None
    payload["conversation_id"] = ticket.conversation_id
    payload["messages"] = _messages(session, ticket.conversation_id)
    payload["updates"] = _updates(session, ticket.id)
    payload["notes"] = _notes(session, ticket.id) if actor.role != "customer" else []
    payload["trace"] = _trace(session, ticket.conversation_id) if actor.role != "customer" else []
    return payload


def add_note(session: Session, actor: Customer, ticket: SupportTicket, body: str) -> dict | None:
    text = clean_text(body, limit=4000)
    if len(text) < 2:
        return None
    note = TicketNote(ticket_id=ticket.id, author_id=actor.id, body=text, created_at=utcnow())
    session.add(note)
    session.flush()
    return {"id": note.id, "author": actor.full_name, "body": note.body, "created_at": _iso(note.created_at)}


def update_ticket(
    session: Session,
    actor: Customer,
    ticket: SupportTicket,
    *,
    status: str | None = None,
    priority: str | None = None,
    assignee_id: int | None = None,
    assign: bool = False,
) -> str | None:
    if status is not None:
        if status not in TICKET_STATUSES:
            return "Choose a valid ticket status."
        if status != ticket.status and status not in STATUS_TRANSITIONS.get(ticket.status, set()):
            return f"A {ticket.status.replace('_', ' ')} ticket cannot move to {status.replace('_', ' ')}."
        if status != ticket.status:
            ticket.status = status
            label = STATUS_LABELS.get(status, status)
            record = f"{actor.full_name} updated this ticket to {label}."
            session.add(
                TicketStatusEvent(
                    ticket_id=ticket.id,
                    actor_id=actor.id,
                    status=status,
                    message=record,
                    created_at=utcnow(),
                )
            )
    if priority is not None:
        if priority not in PRIORITIES:
            return "Choose a valid priority."
        ticket.priority = priority
    if assign:
        if actor.role != "admin":
            return "Only an administrator can assign a ticket."
        if assignee_id is None:
            ticket.assignee_id = None
        else:
            assignee = session.get(Customer, assignee_id)
            if assignee is None or assignee.role != "support_agent" or not assignee.is_active:
                return "Assign the ticket to an active support agent."
            ticket.assignee_id = assignee.id
    session.flush()
    return None


def permitted_conversation_ids(session: Session, actor: Customer) -> set[str]:
    ids = set()
    for ticket in visible_tickets(session, actor, "permitted"):
        if ticket.conversation_id:
            ids.add(ticket.conversation_id)
    return ids


def activity_for(session: Session, actor: Customer) -> list[dict]:
    if actor.role == "admin":
        rows = session.scalars(select(AgentExecutionLog).order_by(AgentExecutionLog.id.desc()).limit(80)).all()
    else:
        allowed = permitted_conversation_ids(session, actor)
        if not allowed:
            return []
        rows = session.scalars(
            select(AgentExecutionLog)
            .where(AgentExecutionLog.conversation_id.in_(allowed))
            .order_by(AgentExecutionLog.id.desc())
            .limit(80)
        ).all()
    return [
        {
            "agent": row.agent_name,
            "tool": row.tool_name,
            "status": row.status,
            "summary": ((row.output_json or {}).get("summary") or (row.output_json or {}).get("message"))
            if isinstance((row.output_json or {}).get("summary") or (row.output_json or {}).get("message"), str)
            else None,
            "conversation_id": row.conversation_id,
            "error": row.error_message,
            "created_at": _iso(row.created_at),
        }
        for row in rows
    ]


def account_brief(person: Customer, session: Session | None = None) -> dict:
    orders = None
    if session is not None and person.role == "customer":
        orders = int(
            session.scalar(select(func.count()).select_from(Order).where(Order.customer_id == person.id)) or 0
        )
    return {
        "id": person.id,
        "full_name": person.full_name,
        "email": person.email,
        "role": person.role,
        "is_active": bool(person.is_active),
        "orders": orders,
    }


def list_accounts(session: Session, role: str | None = None) -> list[dict]:
    statement = select(Customer).order_by(Customer.id.asc())
    if role:
        statement = statement.where(Customer.role == role)
    return [account_brief(row, session) for row in session.scalars(statement).all()]


def admin_counts(session: Session) -> dict:
    def count(model, *where) -> int:
        statement = select(func.count()).select_from(model)
        for clause in where:
            statement = statement.where(clause)
        return int(session.scalar(statement) or 0)

    logs = count(AgentExecutionLog)
    failed = count(AgentExecutionLog, AgentExecutionLog.status.in_(("error", "failed")))
    events = count(WorkflowEvent)
    completed = count(WorkflowEvent, WorkflowEvent.outcome == "completed")
    return {
        "customers": count(Customer, Customer.role == "customer"),
        "support_agents": count(Customer, Customer.role == "support_agent"),
        "tickets_total": count(SupportTicket),
        "tickets_resolved": count(SupportTicket, SupportTicket.status.in_(("resolved", "closed"))),
        "tickets_pending": count(SupportTicket, SupportTicket.status.in_(OPEN_STATUSES)),
        "workflows_total": events,
        "workflows_completed": completed,
        "completion_rate": round(completed / events, 3) if events else None,
        "agent_steps": logs,
        "agent_failures": failed,
        "failure_rate": round(failed / logs, 3) if logs else None,
        "average_reply_seconds": _average_reply_seconds(session),
    }


def _average_reply_seconds(session: Session) -> float | None:
    rows = session.scalars(select(Message).order_by(Message.conversation_id.asc(), Message.id.asc())).all()
    waiting: dict[str, object] = {}
    gaps: list[float] = []
    for row in rows:
        if row.role == "user":
            waiting[row.conversation_id] = row.created_at
        elif row.role == "assistant" and row.conversation_id in waiting:
            start = ensure_utc(waiting.pop(row.conversation_id))
            end = ensure_utc(row.created_at)
            if start and end:
                gaps.append(max(0.0, (end - start).total_seconds()))
    if not gaps:
        return None
    return round(sum(gaps) / len(gaps), 1)


def status_distribution(session: Session) -> list[dict]:
    rows = session.execute(select(SupportTicket.status, func.count()).group_by(SupportTicket.status)).all()
    return [{"status": name, "count": int(total)} for name, total in rows]
