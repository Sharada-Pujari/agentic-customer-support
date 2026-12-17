"""Password hashing, text cleanup, and demo session tokens.

Hashes are self-describing so a later change to the iteration count does not
invalidate demo accounts that were already seeded.
"""

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import AuthSession, Customer

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def ensure_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def clean_text(value: str, limit: int = 4000) -> str:
    cleaned = value.replace("\x00", "").strip()
    return cleaned[:limit]


def valid_email(value: str) -> bool:
    return bool(_EMAIL_RE.fullmatch(value.strip().lower()))


def hash_password(password: str, iterations: int | None = None) -> str:
    rounds = iterations or get_settings().password_iterations
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds)
    return f"pbkdf2_sha256${rounds}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, rounds_text, salt_hex, digest_hex = stored.split("$")
        if algorithm != "pbkdf2_sha256":
            return False
        rounds = int(rounds_text)
        salt = bytes.fromhex(salt_hex)
        candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds)
        return hmac.compare_digest(candidate.hex(), digest_hex)
    except (TypeError, ValueError):
        return False


def create_session(session: Session, customer: Customer) -> str:
    raw = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    expires = utcnow() + timedelta(hours=get_settings().session_ttl_hours)
    session.add(
        AuthSession(
            customer_id=customer.id,
            token_hash=token_hash,
            expires_at=expires,
            created_at=utcnow(),
        )
    )
    session.flush()
    return raw


ROLES = ("customer", "support_agent", "admin")


def apply_role(customer: Customer, role: str) -> None:
    if role not in ROLES:
        raise ValueError(role)
    customer.role = role
    customer.is_admin = role == "admin"


def authenticate_token(session: Session, raw_token: str) -> Customer | None:
    if not raw_token:
        return None
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    record = session.scalar(select(AuthSession).where(AuthSession.token_hash == token_hash))
    if record is None:
        return None
    expires = ensure_utc(record.expires_at)
    if expires is None or expires < utcnow():
        return None
    customer = session.get(Customer, record.customer_id)
    if customer is None or not customer.is_active:
        return None
    return customer


def public_customer(customer: Customer) -> dict:
    role = customer.role if customer.role in ROLES else "customer"
    return {
        "id": customer.id,
        "email": customer.email,
        "full_name": customer.full_name,
        "role": role,
        "is_active": bool(customer.is_active),
        "is_admin": role == "admin",
    }
