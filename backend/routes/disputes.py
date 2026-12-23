from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from database import get_db
from models.dispute import Dispute
from models.user import User
from routes.auth import decode_token

router = APIRouter()
AREAS = {"consumer", "contract", "property", "employment", "family", "criminal", "rti", "other"}


def get_current_user(authorization: Optional[str] = Header(None), db: Session = Depends(get_db)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required")
    claims = decode_token(authorization.split(" ", 1)[1])
    try:
        user_id = int(claims["sub"])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    if not db.query(User.id).filter(User.id == user_id).first():
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return claims


class DisputeCreate(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    area: str
    state: str = Field(min_length=2, max_length=80)
    district: Optional[str] = Field(default=None, max_length=100)
    other_party: Optional[str] = Field(default=None, max_length=160)
    description: str = Field(min_length=20, max_length=10000)
    amount: Optional[str] = Field(default=None, max_length=40)


def serialize(dispute: Dispute):
    return {
        "id": dispute.id,
        "title": dispute.title,
        "area": dispute.area,
        "state": dispute.state,
        "district": dispute.district,
        "other_party": dispute.other_party,
        "description": dispute.description,
        "amount": dispute.amount,
        "status": dispute.status,
        "created_at": dispute.created_at.isoformat() if dispute.created_at else None,
        "updated_at": dispute.updated_at.isoformat() if dispute.updated_at else None,
    }


@router.get("")
def list_disputes(user=Depends(get_current_user), db: Session = Depends(get_db)):
    records = (
        db.query(Dispute)
        .filter(Dispute.user_id == int(user["sub"]))
        .order_by(Dispute.updated_at.desc())
        .all()
    )
    return [serialize(record) for record in records]


@router.post("", status_code=201)
def create_dispute(data: DisputeCreate, user=Depends(get_current_user), db: Session = Depends(get_db)):
    area = data.area.strip().lower()
    if area not in AREAS:
        raise HTTPException(status_code=422, detail="Choose a valid dispute area")
    record = Dispute(
        user_id=int(user["sub"]),
        title=data.title.strip(),
        area=area,
        state=data.state.strip(),
        district=data.district.strip() if data.district else None,
        other_party=data.other_party.strip() if data.other_party else None,
        description=data.description.strip(),
        amount=data.amount.strip() if data.amount else None,
        status="Saved",
        created_at=datetime.utcnow(),
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return serialize(record)


@router.delete("/{dispute_id}")
def delete_dispute(dispute_id: int, user=Depends(get_current_user), db: Session = Depends(get_db)):
    record = (
        db.query(Dispute)
        .filter(Dispute.id == dispute_id, Dispute.user_id == int(user["sub"]))
        .first()
    )
    if not record:
        raise HTTPException(status_code=404, detail="Case record not found")
    db.delete(record)
    db.commit()
    return {"message": "Case record deleted"}
