"""Demo login. Passwords are checked against the seeded hash, not a hardcoded token."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_customer, get_db
from app.config import get_settings
from app.db.models import Customer
from app.schemas.api import LoginRequest
from app.services.security import create_session, public_customer, valid_email, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.get("/demo-accounts")
def demo_accounts(session: Session = Depends(get_db)) -> dict:
    customers = session.scalars(select(Customer).order_by(Customer.id)).all()
    payload = {"accounts": [public_customer(customer) for customer in customers]}
    if get_settings().expose_demo_password:
        payload["password_hint"] = "DemoPass!123"
    return payload


@router.post("/login")
def login(body: LoginRequest, session: Session = Depends(get_db)) -> dict:
    email = body.email.strip().lower()
    if not valid_email(email):
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    customer = session.scalar(select(Customer).where(Customer.email == email))
    if customer is None or not customer.is_active or not verify_password(body.password, customer.password_hash):
        raise HTTPException(status_code=401, detail="The email or password is incorrect.")
    token = create_session(session, customer)
    session.commit()
    return {"token": token, "customer": public_customer(customer)}


@router.get("/me")
def me(customer: Customer = Depends(get_current_customer)) -> dict:
    return {"customer": public_customer(customer)}
