from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_customer, get_db
from app.db.models import Customer
from app.errors import ConfigurationError
from app.graph.builder import get_graph
from app.schemas.api import ChatRequest
from app.services.chat import list_conversations, list_messages, submit_message

router = APIRouter(prefix="/api", tags=["chat"])


def _graph(request_graph=None):
    return request_graph or get_graph()


@router.post("/chat")
def chat(
    body: ChatRequest,
    customer: Customer = Depends(get_current_customer),
    session: Session = Depends(get_db),
) -> dict:
    try:
        graph = get_graph()
    except ConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    try:
        result = submit_message(session, customer, body.message, body.conversation_id, graph)
    except ConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if not result.get("ok"):
        status = 404 if result.get("error") == "not_found" else 422
        raise HTTPException(status_code=status, detail=result.get("message"))
    return result


@router.get("/conversations")
def conversations(
    customer: Customer = Depends(get_current_customer),
    session: Session = Depends(get_db),
) -> dict:
    return {"conversations": list_conversations(session, customer)}


@router.get("/conversations/{conversation_id}")
def conversation_detail(
    conversation_id: str,
    customer: Customer = Depends(get_current_customer),
    session: Session = Depends(get_db),
) -> dict:
    messages = list_messages(session, customer, conversation_id)
    if messages is None:
        raise HTTPException(status_code=404, detail="That conversation was not found.")
    return {"conversation_id": conversation_id, "messages": messages}
