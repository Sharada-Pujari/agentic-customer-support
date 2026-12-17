from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_db, require_admin
from app.db.models import Customer
from app.services.audit import admin_summary

router = APIRouter(prefix="/api/admin", tags=["admin"])


@router.get("/summary")
def summary(
    _admin: Customer = Depends(require_admin),
    session: Session = Depends(get_db),
) -> dict:
    return admin_summary(session)
