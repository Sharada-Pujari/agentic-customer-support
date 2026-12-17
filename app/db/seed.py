"""Synthetic Northstar Goods customers and orders.

Dates are relative to the moment of seeding so refund-window checks stay
meaningful months after this repository was created. No payment provider is
contacted, and no real customer data is used.
"""

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Customer, Order, Refund
from app.services.security import hash_password, utcnow

DEMO_PASSWORD = "DemoPass!123"


def seed(session: Session) -> None:
    existing = session.scalar(select(func.count()).select_from(Customer))
    if existing:
        return

    now = utcnow()
    password_hash = hash_password(DEMO_PASSWORD)
    maya = Customer(
        email="maya.chen@northstar-goods.example",
        full_name="Maya Chen",
        password_hash=password_hash,
        is_admin=False,
        created_at=now,
    )
    luis = Customer(
        email="luis.ortega@northstar-goods.example",
        full_name="Luis Ortega",
        password_hash=password_hash,
        is_admin=False,
        created_at=now,
    )
    priya = Customer(
        email="priya.nair@northstar-goods.example",
        full_name="Priya Nair",
        password_hash=password_hash,
        is_admin=True,
        created_at=now,
    )
    session.add_all([maya, luis, priya])
    session.flush()

    def add_order(customer, code, item, cents, status, destination, **ages):
        ordered_at = now - timedelta(days=ages.get("ordered", 1))
        shipped_at = None
        delivered_at = None
        cancelled_at = None
        if "shipped" in ages:
            shipped_at = now - timedelta(days=ages["shipped"])
        if "delivered" in ages:
            delivered_at = now - timedelta(days=ages["delivered"])
            if shipped_at is None:
                shipped_at = delivered_at - timedelta(days=2)
        if status == "cancelled":
            cancelled_at = now - timedelta(days=ages.get("cancelled", 1))
        session.add(
            Order(
                order_code=code,
                customer_id=customer.id,
                item_name=item,
                amount_cents=cents,
                currency="USD",
                status=status,
                carrier="Northstar Freight" if shipped_at else None,
                tracking_number=f"NSF{code[-4:]}" if shipped_at else None,
                destination=destination,
                ordered_at=ordered_at,
                shipped_at=shipped_at,
                delivered_at=delivered_at,
                cancelled_at=cancelled_at,
            )
        )

    add_order(maya, "ORD-1001", "Harbor Headphones", 12900, "delivered", "Austin, TX", ordered=12, delivered=6)
    add_order(maya, "ORD-1002", "Stoneware Kettle", 4800, "placed", "Austin, TX", ordered=0)
    add_order(maya, "ORD-1003", "Wool Jacket", 8900, "shipped", "Austin, TX", ordered=4, shipped=2)
    add_order(maya, "ORD-1004", "Cedar Lamp", 6000, "delivered", "Austin, TX", ordered=50, delivered=45)
    add_order(maya, "ORD-1005", "Travel Mug", 1800, "cancelled", "Austin, TX", ordered=8, cancelled=3)

    add_order(luis, "ORD-2001", "Field Watch", 22000, "delivered", "Santa Fe, NM", ordered=8, delivered=2)
    add_order(luis, "ORD-2002", "Field Guide", 2400, "placed", "Santa Fe, NM", ordered=1)

    add_order(priya, "ORD-3001", "Linen Sheet Set", 9600, "refund_requested", "Madison, WI", ordered=14, delivered=8)
    add_order(priya, "ORD-3002", "Ceramic Planter", 4200, "delivered", "Madison, WI", ordered=16, delivered=12)
    add_order(priya, "ORD-3003", "Desk Mat", 2500, "refunded", "Madison, WI", ordered=24, delivered=20)
    session.flush()

    def add_refund(code: str, customer: Customer, status: str, key: str, reason: str):
        order = session.scalar(select(Order).where(Order.order_code == code))
        session.add(
            Refund(
                order_id=order.id,
                customer_id=customer.id,
                reason=reason,
                status=status,
                idempotency_key=key,
                amount_cents=order.amount_cents,
                currency="USD",
                created_at=now - timedelta(days=1),
            )
        )

    add_refund(
        "ORD-3001",
        priya,
        "pending",
        "seed-refund-3001",
        "The sheet color does not match the product photo.",
    )
    add_refund(
        "ORD-3003",
        priya,
        "completed",
        "seed-refund-3003",
        "The mat edge split during the first week.",
    )
    session.flush()
