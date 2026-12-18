"""Persist tool calls and workflow outcomes for the admin view."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.context import get_current_session
from app.db.models import AgentExecutionLog, Order, PendingAction, Refund, SupportTicket, WorkflowEvent
from app.services.security import utcnow


def write_tool_log(
    *,
    agent_name: str,
    tool_name: str,
    status: str,
    payload: dict,
    result: dict,
    latency_ms: int,
    error_message: str | None = None,
    session: Session | None = None,
) -> None:
    db = session or get_current_session()
    conversation_id = payload.get("conversation_id") or db.info.get("conversation_id")
    customer_id = payload.get("authenticated_customer_id", payload.get("customer_id"))
    if not isinstance(customer_id, int):
        customer_id = db.info.get("customer_id")
    safe_input = {
        key: value
        for key, value in payload.items()
        if key not in {"password", "token", "authorization"}
    }
    db.add(
        AgentExecutionLog(
            conversation_id=conversation_id,
            customer_id=customer_id if isinstance(customer_id, int) else None,
            agent_name=agent_name,
            tool_name=tool_name,
            status=status,
            input_json=safe_input,
            output_json=result,
            error_message=error_message,
            latency_ms=latency_ms,
            created_at=utcnow(),
        )
    )
    db.flush()


def persist_trace_steps(session: Session, conversation_id: str, customer_id: int, trace: list) -> None:
    """Store the steps the workflow actually produced. Nothing is invented here."""
    already = {
        (row.agent_name, row.status, (row.output_json or {}).get("summary"))
        for row in session.scalars(
            select(AgentExecutionLog).where(
                AgentExecutionLog.conversation_id == conversation_id,
                AgentExecutionLog.tool_name == "step",
            )
        )
    }
    for step in trace or []:
        if not isinstance(step, dict):
            continue
        summary = step.get("summary") if isinstance(step.get("summary"), str) else None
        status = str(step.get("status") or "recorded")[:32]
        agent_name = str(step.get("agent") or "workflow")[:40]
        key = (agent_name, status, summary)
        if key in already:
            continue
        already.add(key)
        session.add(
            AgentExecutionLog(
                conversation_id=conversation_id,
                customer_id=customer_id,
                agent_name=agent_name,
                tool_name="step",
                status=status,
                output_json={"summary": summary} if summary else None,
                error_message=summary if status in {"error", "failed"} else None,
                latency_ms=0,
                created_at=utcnow(),
            )
        )
    session.flush()


def record_workflow_event(
    session: Session,
    *,
    conversation_id: str,
    customer_id: int,
    intent: str | None,
    outcome: str,
) -> None:
    session.add(
        WorkflowEvent(
            conversation_id=conversation_id,
            customer_id=customer_id,
            intent=intent,
            outcome=outcome,
            created_at=utcnow(),
        )
    )
    session.flush()


def admin_summary(session: Session) -> dict:
    def count(model, *where):
        statement = select(func.count()).select_from(model)
        for clause in where:
            statement = statement.where(clause)
        return int(session.scalar(statement) or 0)

    activity_rows = session.execute(
        select(AgentExecutionLog.agent_name, func.count()).group_by(AgentExecutionLog.agent_name)
    ).all()
    tool_rows = session.execute(
        select(AgentExecutionLog.tool_name, func.count()).group_by(AgentExecutionLog.tool_name)
    ).all()
    outcome_rows = session.execute(
        select(WorkflowEvent.outcome, func.count()).group_by(WorkflowEvent.outcome)
    ).all()
    return {
        "tickets": {
            "open": count(SupportTicket, SupportTicket.status == "open"),
            "total": count(SupportTicket),
        },
        "agent_activity": [
            {"agent": name, "count": int(total)} for name, total in activity_rows
        ],
        "tool_activity": [
            {"tool": name, "count": int(total)} for name, total in tool_rows
        ],
        "outcomes": [
            {"outcome": name, "count": int(total)} for name, total in outcome_rows
        ],
        "pending_actions": count(PendingAction, PendingAction.status == "pending"),
        "refunds": count(Refund),
        "cancellations": count(Order, Order.status == "cancelled"),
    }
