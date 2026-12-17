from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_customer, get_db
from app.db.models import Customer
from app.errors import ConfigurationError
from app.graph.builder import get_graph
from app.services.chat import resolve_approval

router = APIRouter(prefix="/api/approvals", tags=["approvals"])


def _decide(action_id: int, decision: str, customer: Customer, session: Session) -> dict:
    try:
        graph = get_graph()
    except ConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    result = resolve_approval(session, customer, action_id, decision, graph)
    if not result.get("ok"):
        status = {"not_found": 404, "conflict": 409, "invalid_input": 422}.get(result.get("error"), 400)
        raise HTTPException(status_code=status, detail=result.get("message"))
    return result


@router.post("/{action_id}/approve")
def approve(
    action_id: int,
    customer: Customer = Depends(get_current_customer),
    session: Session = Depends(get_db),
) -> dict:
    return _decide(action_id, "approved", customer, session)


@router.post("/{action_id}/reject")
def reject(
    action_id: int,
    customer: Customer = Depends(get_current_customer),
    session: Session = Depends(get_db),
) -> dict:
    return _decide(action_id, "rejected", customer, session)
