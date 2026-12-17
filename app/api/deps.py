"""Shared FastAPI dependencies."""

from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.db.models import Customer
from app.db.session import SessionLocal
from app.services.security import authenticate_token


def get_db():
    session = SessionLocal()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_current_customer(
    authorization: str | None = Header(default=None),
    session: Session = Depends(get_db),
) -> Customer:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(status_code=401, detail="Authentication is required.")
    token = authorization.split(" ", 1)[1].strip()
    customer = authenticate_token(session, token)
    if customer is None:
        raise HTTPException(status_code=401, detail="The session is invalid or has expired.")
    return customer


def require_role(*roles: str):
    def checker(customer: Customer = Depends(get_current_customer)) -> Customer:
        if customer.role not in roles:
            raise HTTPException(status_code=403, detail="You do not have access to this.")
        return customer

    return checker


def require_customer(customer: Customer = Depends(get_current_customer)) -> Customer:
    if customer.role != "customer":
        raise HTTPException(status_code=403, detail="This action is available to customers only.")
    return customer


def require_admin(customer: Customer = Depends(get_current_customer)) -> Customer:
    if customer.role != "admin":
        raise HTTPException(status_code=403, detail="An administrator account is required.")
    return customer
