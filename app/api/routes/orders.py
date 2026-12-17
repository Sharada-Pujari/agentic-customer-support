from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.api.deps import get_current_customer, get_db
from app.db.models import Customer
from app.services.support import get_customer_orders, get_order_details

router = APIRouter(prefix="/api/orders", tags=["orders"])


def _raise_for_lookup(result: dict) -> dict:
    if result.get("ok"):
        return result["data"]
    error = result.get("error")
    status = {"unauthorized": 403, "not_found": 404, "invalid_input": 422}.get(error, 400)
    raise HTTPException(status_code=status, detail=result.get("message"))


@router.get("")
def list_orders(
    customer: Customer = Depends(get_current_customer),
    session: Session = Depends(get_db),
) -> dict:
    result = get_customer_orders(session, customer.id)
    return _raise_for_lookup(result)


@router.get("/{order_id}")
def order_detail(
    order_id: str,
    customer: Customer = Depends(get_current_customer),
    session: Session = Depends(get_db),
) -> dict:
    result = get_order_details(session, order_id, customer.id)
    return _raise_for_lookup(result)
