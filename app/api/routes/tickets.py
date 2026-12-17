from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_customer
from app.db.models import Customer
from app.schemas.api import TicketRequest
from app.services.chat import _owned_conversation
from app.services.desk import customer_overview, customer_tickets, ticket_detail, ticket_for_actor
from app.services.support import create_support_ticket

router = APIRouter(prefix="/api/tickets", tags=["tickets"])


@router.post("")
def create_ticket(
    body: TicketRequest,
    customer: Customer = Depends(require_customer),
    session: Session = Depends(get_db),
) -> dict:
    if body.conversation_id and _owned_conversation(session, customer, body.conversation_id) is None:
        raise HTTPException(status_code=404, detail="That conversation was not found.")
    result = create_support_ticket(session, customer.id, body.query, body.conversation_id)
    if not result.get("ok"):
        raise HTTPException(status_code=422, detail=result.get("message"))
    session.commit()
    return result


@router.get("/overview")
def overview(
    customer: Customer = Depends(require_customer),
    session: Session = Depends(get_db),
) -> dict:
    return customer_overview(session, customer)


@router.get("")
def my_tickets(
    customer: Customer = Depends(require_customer),
    session: Session = Depends(get_db),
) -> dict:
    return {"tickets": customer_tickets(session, customer)}


@router.get("/{ticket_id}")
def my_ticket(
    ticket_id: int,
    customer: Customer = Depends(require_customer),
    session: Session = Depends(get_db),
) -> dict:
    ticket = ticket_for_actor(session, customer, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=404, detail="That ticket was not found.")
    return ticket_detail(session, customer, ticket)
