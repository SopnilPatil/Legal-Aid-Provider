from datetime import datetime
from sqlalchemy import Column, DateTime, Integer, String
from database import Base


class EmailOTP(Base):
    __tablename__ = 'email_otps'

    id            = Column(Integer, primary_key=True, index=True)
    email         = Column(String(255), unique=True, index=True, nullable=False)
    name          = Column(String(255), nullable=False)
    password_hash = Column(String(255), nullable=False)
    otp_hash      = Column(String(128), nullable=False)
    attempts      = Column(Integer, nullable=False, default=0)
    expires_at    = Column(DateTime, nullable=False)
    last_sent_at  = Column(DateTime, nullable=False, default=datetime.utcnow)
    created_at    = Column(DateTime, nullable=False, default=datetime.utcnow)
