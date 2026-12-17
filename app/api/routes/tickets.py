from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_customer, get_db
from app.db.models import Customer
from app.schemas.api import TicketRequest
from app.services.chat import _owned_conversation
from app.services.support import create_support_ticket

router = APIRouter(prefix="/api/tickets", tags=["tickets"])


@router.post("")
def create_ticket(
    body: TicketRequest,
    customer: Customer = Depends(get_current_customer),
    session: Session = Depends(get_db),
) -> dict:
    if body.conversation_id and _owned_conversation(session, customer, body.conversation_id) is None:
        raise HTTPException(status_code=404, detail="That conversation was not found.")
    result = create_support_ticket(session, customer.id, body.query, body.conversation_id)
    if not result.get("ok"):
        raise HTTPException(status_code=422, detail=result.get("message"))
    session.commit()
    return result
