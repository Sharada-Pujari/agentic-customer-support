"""Administrator management. These routes never approve a customer refund or cancellation."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_admin
from app.config import get_settings
from app.db.models import Customer
from app.schemas.api import AccountUpdate, DemoOrderRequest, PolicyUpload, TicketUpdate
from app.services.audit import admin_summary
from app.services.desk import (
    account_brief,
    activity_for,
    admin_counts,
    list_accounts,
    status_distribution,
    ticket_brief,
    ticket_detail,
    ticket_for_actor,
    update_ticket,
    visible_tickets,
)
from app.services.policies import delete_policy, list_policies, reindex_policies, save_policy
from app.services.support import create_demo_order
from app.services.security import ROLES, apply_role

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/summary")
def summary(
    _admin: Customer = Depends(require_admin),
    session: Session = Depends(get_db),
) -> dict:
    payload = admin_summary(session)
    payload["accounts"] = admin_counts(session)
    return payload


@router.get("/overview")
def overview(
    _admin: Customer = Depends(require_admin),
    session: Session = Depends(get_db),
) -> dict:
    return admin_counts(session)


@router.get("/users")
def users(
    _admin: Customer = Depends(require_admin),
    session: Session = Depends(get_db),
) -> dict:
    return {"users": list_accounts(session)}


@router.patch("/users/{user_id}")
def update_user(
    user_id: int,
    body: AccountUpdate,
    actor: Customer = Depends(require_admin),
    session: Session = Depends(get_db),
) -> dict:
    person = session.get(Customer, user_id)
    if person is None:
        raise HTTPException(status_code=404, detail="That account was not found.")
    if body.role is not None:
        if body.role not in ROLES:
            raise HTTPException(status_code=422, detail="Unknown role.")
        if person.id == actor.id and body.role != actor.role:
            raise HTTPException(status_code=403, detail="You cannot change your own role.")
        apply_role(person, body.role)
    if body.is_active is not None:
        if person.id == actor.id and body.is_active is False:
            raise HTTPException(status_code=403, detail="You cannot deactivate your own account.")
        person.is_active = body.is_active
    session.commit()
    return account_brief(person, session)


@router.get("/customers")
def customers(
    _admin: Customer = Depends(require_admin),
    session: Session = Depends(get_db),
) -> dict:
    return {"customers": list_accounts(session, "customer")}


@router.get("/support-agents")
def support_agents(
    _admin: Customer = Depends(require_admin),
    session: Session = Depends(get_db),
) -> dict:
    return {"agents": list_accounts(session, "support_agent")}


@router.get("/tickets")
def tickets(
    actor: Customer = Depends(require_admin),
    session: Session = Depends(get_db),
) -> dict:
    rows = visible_tickets(session, actor, "all")
    return {"tickets": [ticket_brief(row, session) for row in rows]}


@router.get("/tickets/{ticket_id}")
def ticket(
    ticket_id: int,
    actor: Customer = Depends(require_admin),
    session: Session = Depends(get_db),
) -> dict:
    row = ticket_for_actor(session, actor, ticket_id)
    if row is None:
        raise HTTPException(status_code=404, detail="That ticket was not found.")
    return ticket_detail(session, actor, row)


@router.patch("/tickets/{ticket_id}")
def change_ticket(
    ticket_id: int,
    body: TicketUpdate,
    actor: Customer = Depends(require_admin),
    session: Session = Depends(get_db),
) -> dict:
    row = ticket_for_actor(session, actor, ticket_id)
    if row is None:
        raise HTTPException(status_code=404, detail="That ticket was not found.")
    error = update_ticket(
        session,
        actor,
        row,
        status=body.status,
        priority=body.priority,
        assignee_id=body.assignee_id,
        assign="assignee_id" in body.model_fields_set,
    )
    if error:
        raise HTTPException(status_code=422, detail=error)
    session.commit()
    return ticket_brief(row, session)


@router.post("/orders")
def create_order(
    body: DemoOrderRequest,
    _admin: Customer = Depends(require_admin),
    session: Session = Depends(get_db),
) -> dict:
    result = create_demo_order(session, body.customer_id, body.item_name, body.amount_cents, body.status)
    if not result.get("ok"):
        status = 404 if result.get("error") == "not_found" else 422
        raise HTTPException(status_code=status, detail=result.get("message"))
    session.commit()
    return result["data"]


@router.get("/policies")
def policies(_admin: Customer = Depends(require_admin)) -> dict:
    return {"policies": list_policies()}


@router.post("/policies")
def upload_policy(body: PolicyUpload, _admin: Customer = Depends(require_admin)) -> dict:
    error = save_policy(body.filename, body.text)
    if error:
        raise HTTPException(status_code=422, detail=error)
    return {"filename": body.filename.strip().lower(), "saved": True}


@router.delete("/policies/{filename}")
def remove_policy(filename: str, _admin: Customer = Depends(require_admin)) -> dict:
    error = delete_policy(filename)
    if error:
        raise HTTPException(status_code=404, detail=error)
    return {"filename": filename, "deleted": True}


@router.post("/policies/reindex")
def reindex(_admin: Customer = Depends(require_admin)) -> dict:
    try:
        count = reindex_policies()
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Policy re-index failed.") from exc
    return {"chunks": count}


@router.get("/logs")
def logs(
    actor: Customer = Depends(require_admin),
    session: Session = Depends(get_db),
) -> dict:
    return {"logs": activity_for(session, actor)}


@router.get("/analytics")
def analytics(
    _admin: Customer = Depends(require_admin),
    session: Session = Depends(get_db),
) -> dict:
    return {"counts": admin_counts(session), "ticket_status": status_distribution(session)}


@router.get("/settings")
def settings_view(_admin: Customer = Depends(require_admin)) -> dict:
    settings = get_settings()
    return {
        "app_name": settings.app_name,
        "llm_backend": settings.llm_backend,
        "embedding_backend": settings.embedding_backend,
        "refund_window_days": settings.refund_window_days,
        "checkpointer_backend": settings.checkpointer_backend,
    }
