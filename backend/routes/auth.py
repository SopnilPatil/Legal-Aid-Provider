from fastapi import APIRouter, HTTPException, Depends, Header
from sqlalchemy.orm import Session
from sqlalchemy import func
from pydantic import BaseModel, Field
import bcrypt
import hashlib
import hmac
from jose import jwt
from datetime import datetime, timedelta
import os
import secrets
import re
from dotenv import load_dotenv
from pathlib import Path
from database import get_db
from models.user import User
from models.conversation import Conversation
from models.dispute import Dispute
from models.email_otp import EmailOTP
from utils.email import send_reset_email, send_signup_otp_email

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(dotenv_path=BASE_DIR / '.env')

router       = APIRouter()
SECRET_KEY   = os.getenv('SECRET_KEY', '').strip()
if len(SECRET_KEY.encode('utf-8')) < 32:
    raise RuntimeError('SECRET_KEY must be configured with at least 32 bytes in backend/.env.')
ALGORITHM    = 'HS256'
TOKEN_EXPIRE = 60 * 24 * 7
OTP_EXPIRE_MINUTES = 10
OTP_RESEND_COOLDOWN_SECONDS = 60
OTP_MAX_ATTEMPTS = 5
EMAIL_PATTERN = re.compile(r'^[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+$')
OTP_PATTERN = re.compile(r'^\d{6}$')


def _hash_otp(email: str, otp_code: str) -> str:
    payload = f'{email}:{otp_code}'.encode('utf-8')
    return hmac.new(SECRET_KEY.encode('utf-8'), payload, hashlib.sha256).hexdigest()


def _generate_otp() -> str:
    return f'{secrets.randbelow(1_000_000):06d}'


def normalize_email(value: str) -> str:
    email = value.strip().casefold()
    if len(email) > 254 or not EMAIL_PATTERN.fullmatch(email):
        raise HTTPException(status_code=422, detail='Enter a valid email address')
    return email

def hash_password(p: str) -> str:
    pwd_bytes = p.encode('utf-8')
    if len(pwd_bytes) > 72:
        raise HTTPException(status_code=422, detail='Password must be no more than 72 UTF-8 bytes')
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(pwd_bytes, salt).decode('utf-8')

def verify_password(p: str, h: str) -> bool:
    try:
        pwd_bytes = p.encode('utf-8')
        if len(pwd_bytes) > 72:
            return False
        h_bytes = h.encode('utf-8') if isinstance(h, str) else h
        return bcrypt.checkpw(pwd_bytes, h_bytes)
    except Exception:
        return False

def create_token(user_id, email):
    expire = datetime.utcnow() + timedelta(minutes=TOKEN_EXPIRE)
    return jwt.encode(
        {'sub': str(user_id), 'email': email, 'exp': expire},
        SECRET_KEY, algorithm=ALGORITHM
    )

def decode_token(token):
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except Exception:
        raise HTTPException(status_code=401, detail='Invalid or expired token')

# ── Request schemas ──
class SignupRequest(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=12, max_length=72)

class ResendOtpRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)

class VerifySignupOtpRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    otp: str = Field(min_length=6, max_length=6)

class LoginRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)
    password: str = Field(min_length=1, max_length=72)

class ForgotPasswordRequest(BaseModel):
    email: str = Field(min_length=5, max_length=254)

class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=32, max_length=128)
    new_password: str = Field(min_length=12, max_length=72)

class DeleteAccountRequest(BaseModel):
    password: str = Field(min_length=1, max_length=72)


# ── Signup OTP: Step 1 — Request OTP ──
@router.post('/signup/request-otp')
def request_signup_otp(data: SignupRequest, db: Session = Depends(get_db)):
    email = normalize_email(data.email)
    name = data.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail='Name cannot be blank')
    if len(data.password.encode('utf-8')) > 72:
        raise HTTPException(status_code=422, detail='Password must be no more than 72 UTF-8 bytes')
    if db.query(User).filter(func.lower(User.email) == email).first():
        raise HTTPException(status_code=400, detail='Email already registered')

    now = datetime.utcnow()
    pending = db.query(EmailOTP).filter(func.lower(EmailOTP.email) == email).first()
    if pending and pending.last_sent_at:
        elapsed = (now - pending.last_sent_at).total_seconds()
        if elapsed < OTP_RESEND_COOLDOWN_SECONDS:
            wait = max(1, int(OTP_RESEND_COOLDOWN_SECONDS - elapsed))
            raise HTTPException(
                status_code=429,
                detail=f'Please wait {wait} seconds before requesting another code.'
            )

    otp_code = _generate_otp()
    otp_hash = _hash_otp(email, otp_code)
    pwd_hash = hash_password(data.password)
    expires_at = now + timedelta(minutes=OTP_EXPIRE_MINUTES)

    sent = send_signup_otp_email(email, otp_code, name, expires_minutes=OTP_EXPIRE_MINUTES)
    if not sent:
        raise HTTPException(
            status_code=503,
            detail='Unable to send verification email. Check MAIL_EMAIL and MAIL_PASSWORD (Gmail App Password) in backend/.env.'
        )

    if pending:
        pending.name = name
        pending.password_hash = pwd_hash
        pending.otp_hash = otp_hash
        pending.attempts = 0
        pending.expires_at = expires_at
        pending.last_sent_at = now
    else:
        pending = EmailOTP(
            email=email,
            name=name,
            password_hash=pwd_hash,
            otp_hash=otp_hash,
            attempts=0,
            expires_at=expires_at,
            last_sent_at=now,
        )
        db.add(pending)
    db.commit()

    return {
        'message': f'A 6-digit verification code has been sent to {email}.',
        'email': email,
        'expires_in_seconds': OTP_EXPIRE_MINUTES * 60,
        'resend_after_seconds': OTP_RESEND_COOLDOWN_SECONDS,
    }


# ── Signup OTP: Resend OTP ──
@router.post('/signup/resend-otp')
def resend_signup_otp(data: ResendOtpRequest, db: Session = Depends(get_db)):
    email = normalize_email(data.email)
    if db.query(User).filter(func.lower(User.email) == email).first():
        raise HTTPException(status_code=400, detail='Email already registered')

    pending = db.query(EmailOTP).filter(func.lower(EmailOTP.email) == email).first()
    if not pending:
        raise HTTPException(status_code=400, detail='No pending signup found for this email. Please start again.')

    now = datetime.utcnow()
    elapsed = (now - pending.last_sent_at).total_seconds()
    if elapsed < OTP_RESEND_COOLDOWN_SECONDS:
        wait = max(1, int(OTP_RESEND_COOLDOWN_SECONDS - elapsed))
        raise HTTPException(
            status_code=429,
            detail=f'Please wait {wait} seconds before requesting another code.'
        )

    otp_code = _generate_otp()
    sent = send_signup_otp_email(email, otp_code, pending.name, expires_minutes=OTP_EXPIRE_MINUTES)
    if not sent:
        raise HTTPException(
            status_code=503,
            detail='Unable to send verification email. Check MAIL_EMAIL and MAIL_PASSWORD (Gmail App Password) in backend/.env.'
        )

    pending.otp_hash = _hash_otp(email, otp_code)
    pending.attempts = 0
    pending.expires_at = now + timedelta(minutes=OTP_EXPIRE_MINUTES)
    pending.last_sent_at = now
    db.commit()

    return {
        'message': f'A new verification code has been sent to {email}.',
        'email': email,
        'expires_in_seconds': OTP_EXPIRE_MINUTES * 60,
        'resend_after_seconds': OTP_RESEND_COOLDOWN_SECONDS,
    }


# ── Signup OTP: Step 2 — Verify OTP & create account ──
@router.post('/signup/verify-otp')
def verify_signup_otp(data: VerifySignupOtpRequest, db: Session = Depends(get_db)):
    email = normalize_email(data.email)
    otp_code = data.otp.strip()
    if not OTP_PATTERN.fullmatch(otp_code):
        raise HTTPException(status_code=422, detail='Enter a valid 6-digit verification code')

    pending = db.query(EmailOTP).filter(func.lower(EmailOTP.email) == email).first()
    if not pending:
        raise HTTPException(status_code=400, detail='No pending verification found. Please request a new code.')

    now = datetime.utcnow()
    if now > pending.expires_at:
        db.delete(pending)
        db.commit()
        raise HTTPException(status_code=400, detail='Verification code has expired. Please request a new code.')

    if pending.attempts >= OTP_MAX_ATTEMPTS:
        db.delete(pending)
        db.commit()
        raise HTTPException(status_code=429, detail='Too many incorrect attempts. Please request a new code.')

    expected_hash = _hash_otp(email, otp_code)
    if not hmac.compare_digest(pending.otp_hash, expected_hash):
        pending.attempts += 1
        remaining = OTP_MAX_ATTEMPTS - pending.attempts
        if remaining <= 0:
            db.delete(pending)
            db.commit()
            raise HTTPException(status_code=429, detail='Too many incorrect attempts. Please request a new code.')
        db.commit()
        raise HTTPException(
            status_code=400,
            detail=f'Invalid verification code. {remaining} attempt(s) remaining.'
        )

    if db.query(User).filter(func.lower(User.email) == email).first():
        db.delete(pending)
        db.commit()
        raise HTTPException(status_code=400, detail='Email already registered')

    user = User(
        name=pending.name,
        email=pending.email,
        password=pending.password_hash,
    )
    db.add(user)
    db.delete(pending)
    db.commit()
    db.refresh(user)
    return {
        'token': create_token(user.id, user.email),
        'name': user.name,
        'email': user.email,
    }


# ── Legacy direct signup disabled (OTP required) ──
@router.post('/signup')
def signup(data: SignupRequest, db: Session = Depends(get_db)):
    raise HTTPException(
        status_code=403,
        detail='Email OTP verification is required. Request a code at /api/auth/signup/request-otp first.'
    )


# ── Login ──
@router.post('/login')
def login(data: LoginRequest, db: Session = Depends(get_db)):
    email = normalize_email(data.email)
    user = db.query(User).filter(func.lower(User.email) == email).first()
    if not user or not verify_password(data.password, user.password):
        raise HTTPException(status_code=401, detail='Invalid email or password')
    return {
        'token': create_token(user.id, user.email),
        'name':  user.name,
        'email': user.email
    }


# ── Forgot password ──
@router.post('/forgot-password')
def forgot_password(data: ForgotPasswordRequest, db: Session = Depends(get_db)):
    """
    What this does:
    1. Checks if email exists in database
    2. Generates a random secure token
    3. Saves token + expiry to database
    4. Sends email with reset link

    Why we don't say "email not found":
    Security reason — if we say "email not found",
    attackers can use this to find out which emails
    are registered. So we always return the same
    success message regardless.
    """
    email = normalize_email(data.email)
    user = db.query(User).filter(func.lower(User.email) == email).first()

    if user:
        # Generate a secure random token — 32 random bytes = 64 character hex string
        reset_token = secrets.token_hex(32)

        # Token expires in 15 minutes
        expiry = datetime.utcnow() + timedelta(minutes=15)

        # Save token to database
        user.reset_token        = reset_token
        user.reset_token_expiry = expiry
        db.commit()

        # Send reset email
        send_reset_email(user.email, reset_token, user.name)

    # Always return same message — security best practice
    return {'message': 'If this email is registered, a reset link has been sent.'}


# ── Reset password ──
@router.post('/reset-password')
def reset_password(data: ResetPasswordRequest, db: Session = Depends(get_db)):
    """
    What this does:
    1. Finds user by reset token
    2. Checks token has not expired
    3. Updates password with new bcrypt hash
    4. Clears the reset token so it cannot be used again
    """

    # Find user by token
    user = db.query(User).filter(User.reset_token == data.token).first()

    # Token not found
    if not user:
        raise HTTPException(status_code=400, detail='Invalid or expired reset link')

    # Token expired
    if not user.reset_token_expiry or datetime.utcnow() > user.reset_token_expiry:
        raise HTTPException(status_code=400, detail='Reset link has expired. Please request a new one.')

    if len(data.new_password.encode('utf-8')) > 72:
        raise HTTPException(status_code=422, detail='Password must be no more than 72 UTF-8 bytes')

    # Update password with new hash
    user.password           = hash_password(data.new_password)

    # Clear the token — cannot be used again
    user.reset_token        = None
    user.reset_token_expiry = None

    db.commit()

    return {'message': 'Password reset successfully. You can now login with your new password.'}


@router.delete('/account')
def delete_account(
    data: DeleteAccountRequest,
    authorization: str | None = Header(None),
    db: Session = Depends(get_db),
):
    """Delete the authenticated account and its active database records."""
    if not authorization or not authorization.startswith('Bearer '):
        raise HTTPException(status_code=401, detail='Authentication required')
    claims = decode_token(authorization.split(' ', 1)[1])
    try:
        user_id = int(claims['sub'])
    except (KeyError, TypeError, ValueError):
        raise HTTPException(status_code=401, detail='Invalid or expired token')

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=401, detail='Invalid or expired token')
    if not verify_password(data.password, user.password):
        raise HTTPException(status_code=401, detail='Password confirmation failed')

    try:
        db.query(Conversation).filter(Conversation.user_id == user_id).delete(synchronize_session=False)
        db.query(Dispute).filter(Dispute.user_id == user_id).delete(synchronize_session=False)
        db.delete(user)
        db.commit()
    except Exception:
        db.rollback()
        raise HTTPException(status_code=500, detail='Unable to delete the account records')

    return {'message': 'Account and its active conversations and case records were deleted'}
