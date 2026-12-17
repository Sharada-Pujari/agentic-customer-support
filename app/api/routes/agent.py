"""Support-agent workspace. Access is limited to permitted tickets."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_role
from app.db.models import Customer
from app.schemas.api import NoteRequest, TicketUpdate
from app.services.desk import (
    activity_for,
    add_note,
    agent_summary,
    ticket_brief,
    ticket_detail,
    ticket_for_actor,
    update_ticket,
    visible_tickets,
)

router = APIRouter(prefix="/api/agent", tags=["agent"])


@router.get("/summary")
def summary(
    actor: Customer = Depends(require_role("support_agent")),
    session: Session = Depends(get_db),
) -> dict:
    return agent_summary(session, actor)


@router.get("/tickets")
def tickets(
    view: str = "assigned",
    actor: Customer = Depends(require_role("support_agent")),
    session: Session = Depends(get_db),
) -> dict:
    if view not in {"assigned", "permitted", "escalated", "conversations"}:
        raise HTTPException(status_code=422, detail="Unknown ticket view.")
    rows = visible_tickets(session, actor, view)
    return {"tickets": [ticket_brief(row, session) for row in rows]}


@router.get("/tickets/{ticket_id}")
def ticket(
    ticket_id: int,
    actor: Customer = Depends(require_role("support_agent")),
    session: Session = Depends(get_db),
) -> dict:
    row = ticket_for_actor(session, actor, ticket_id)
    if row is None:
        raise HTTPException(status_code=404, detail="That ticket was not found.")
    return ticket_detail(session, actor, row)


@router.post("/tickets/{ticket_id}/notes")
def note(
    ticket_id: int,
    body: NoteRequest,
    actor: Customer = Depends(require_role("support_agent")),
    session: Session = Depends(get_db),
) -> dict:
    row = ticket_for_actor(session, actor, ticket_id)
    if row is None:
        raise HTTPException(status_code=404, detail="That ticket was not found.")
    saved = add_note(session, actor, row, body.body)
    if saved is None:
        raise HTTPException(status_code=422, detail="Write a short note.")
    session.commit()
    return saved


@router.patch("/tickets/{ticket_id}")
def change_ticket(
    ticket_id: int,
    body: TicketUpdate,
    actor: Customer = Depends(require_role("support_agent")),
    session: Session = Depends(get_db),
) -> dict:
    row = ticket_for_actor(session, actor, ticket_id)
    if row is None:
        raise HTTPException(status_code=404, detail="That ticket was not found.")
    if body.assignee_id is not None:
        raise HTTPException(status_code=403, detail="Only an administrator can assign a ticket.")
    error = update_ticket(session, actor, row, status=body.status, priority=body.priority)
    if error:
        raise HTTPException(status_code=422, detail=error)
    session.commit()
    return ticket_brief(row, session)


@router.get("/activity")
def activity(
    actor: Customer = Depends(require_role("support_agent")),
    session: Session = Depends(get_db),
) -> dict:
    return {"activity": activity_for(session, actor)}
