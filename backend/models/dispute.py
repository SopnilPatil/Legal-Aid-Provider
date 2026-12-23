from datetime import datetime

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String, Text

from database import Base


class Dispute(Base):
    __tablename__ = "disputes"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    title = Column(String(160), nullable=False)
    area = Column(String(40), nullable=False)
    state = Column(String(80), nullable=False)
    district = Column(String(100), nullable=True)
    other_party = Column(String(160), nullable=True)
    description = Column(Text, nullable=False)
    amount = Column(String(40), nullable=True)
    status = Column(String(30), nullable=False, default="Needs review")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
