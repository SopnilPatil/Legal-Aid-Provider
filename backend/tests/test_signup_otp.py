import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Use an isolated temporary SQLite database for module import.
_TMP_DB = Path(tempfile.gettempdir()) / "test_signup_otp_import.db"
os.environ.setdefault("DATABASE_URL", f"sqlite:///{_TMP_DB.as_posix()}")
os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-bytes-long-0123456789")

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from fastapi import HTTPException

from database import Base
from models.user import User
from models.email_otp import EmailOTP
from routes.auth import (
    ResendOtpRequest,
    SignupRequest,
    VerifySignupOtpRequest,
    request_signup_otp,
    resend_signup_otp,
    signup,
    verify_signup_otp,
)


class SignupOtpTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine(
            "sqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        Base.metadata.create_all(bind=self.engine)
        self.Session = sessionmaker(autocommit=False, autoflush=False, bind=self.engine)
        self.db = self.Session()

    def tearDown(self):
        self.db.close()
        self.engine.dispose()

    def test_legacy_direct_signup_blocked(self):
        req = SignupRequest(name="Alice", email="alice@example.com", password="VeryStrongPassword123!")
        with self.assertRaises(HTTPException) as ctx:
            signup(req, db=self.db)
        self.assertEqual(ctx.exception.status_code, 403)

    def test_full_otp_signup_flow(self):
        captured = {}

        def fake_send(to_email, otp_code, user_name, expires_minutes=10):
            captured["email"] = to_email
            captured["otp"] = otp_code
            captured["name"] = user_name
            return True

        with patch("routes.auth.send_signup_otp_email", side_effect=fake_send):
            resp = request_signup_otp(
                SignupRequest(name="Alice Test", email="Alice@Example.com", password="VeryStrongPassword123!"),
                db=self.db,
            )
        self.assertEqual(resp["email"], "alice@example.com")
        self.assertNotIn("otp", resp)
        self.assertEqual(len(captured["otp"]), 6)

        # User must NOT exist yet before OTP verification
        self.assertIsNone(self.db.query(User).filter(User.email == "alice@example.com").first())
        pending = self.db.query(EmailOTP).filter(EmailOTP.email == "alice@example.com").first()
        self.assertIsNotNone(pending)
        # OTP must be stored hashed, not plaintext
        self.assertNotEqual(pending.otp_hash, captured["otp"])

        # Wrong OTP increments attempts
        wrong_otp = "000000" if captured["otp"] != "000000" else "999999"
        with self.assertRaises(HTTPException) as ctx:
            verify_signup_otp(VerifySignupOtpRequest(email="alice@example.com", otp=wrong_otp), db=self.db)
        self.assertEqual(ctx.exception.status_code, 400)
        self.assertEqual(self.db.query(EmailOTP).first().attempts, 1)

        # Correct OTP creates user and clears pending row
        verified = verify_signup_otp(
            VerifySignupOtpRequest(email="alice@example.com", otp=captured["otp"]),
            db=self.db,
        )
        self.assertIn("token", verified)
        self.assertEqual(verified["email"], "alice@example.com")
        self.assertIsNotNone(self.db.query(User).filter(User.email == "alice@example.com").first())
        self.assertIsNone(self.db.query(EmailOTP).filter(EmailOTP.email == "alice@example.com").first())

    def test_resend_cooldown_and_expiry(self):
        sent_otps = []

        def fake_send(to_email, otp_code, user_name, expires_minutes=10):
            sent_otps.append(otp_code)
            return True

        with patch("routes.auth.send_signup_otp_email", side_effect=fake_send):
            request_signup_otp(
                SignupRequest(name="Bob", email="bob@example.com", password="VeryStrongPassword123!"),
                db=self.db,
            )
            # Immediate resend rejected (429)
            with self.assertRaises(HTTPException) as ctx:
                resend_signup_otp(ResendOtpRequest(email="bob@example.com"), db=self.db)
            self.assertEqual(ctx.exception.status_code, 429)

            # Simulate cooldown passed
            pending = self.db.query(EmailOTP).filter(EmailOTP.email == "bob@example.com").first()
            pending.last_sent_at = datetime.utcnow() - timedelta(seconds=61)
            self.db.commit()

            resend_signup_otp(ResendOtpRequest(email="bob@example.com"), db=self.db)
            self.assertEqual(len(sent_otps), 2)

        # Simulate expired OTP
        pending = self.db.query(EmailOTP).filter(EmailOTP.email == "bob@example.com").first()
        pending.expires_at = datetime.utcnow() - timedelta(seconds=1)
        self.db.commit()
        with self.assertRaises(HTTPException) as ctx:
            verify_signup_otp(VerifySignupOtpRequest(email="bob@example.com", otp=sent_otps[-1]), db=self.db)
        self.assertEqual(ctx.exception.status_code, 400)

    def test_email_failure_returns_503_and_does_not_persist_pending(self):
        with patch("routes.auth.send_signup_otp_email", return_value=False):
            with self.assertRaises(HTTPException) as ctx:
                request_signup_otp(
                    SignupRequest(name="Carol", email="carol@example.com", password="VeryStrongPassword123!"),
                    db=self.db,
                )
        self.assertEqual(ctx.exception.status_code, 503)
        self.assertIsNone(self.db.query(EmailOTP).filter(EmailOTP.email == "carol@example.com").first())

    def test_max_attempts_deletes_pending_otp(self):
        captured = {}
        with patch(
            "routes.auth.send_signup_otp_email",
            side_effect=lambda to_email, otp_code, user_name, expires_minutes=10: captured.setdefault("otp", otp_code) and True,
        ):
            request_signup_otp(
                SignupRequest(name="Dan", email="dan@example.com", password="VeryStrongPassword123!"),
                db=self.db,
            )
        wrong = "111111" if captured["otp"] != "111111" else "222222"
        for i in range(4):
            with self.assertRaises(HTTPException) as ctx:
                verify_signup_otp(VerifySignupOtpRequest(email="dan@example.com", otp=wrong), db=self.db)
            self.assertEqual(ctx.exception.status_code, 400)
        with self.assertRaises(HTTPException) as ctx:
            verify_signup_otp(VerifySignupOtpRequest(email="dan@example.com", otp=wrong), db=self.db)
        self.assertEqual(ctx.exception.status_code, 429)
        self.assertIsNone(self.db.query(EmailOTP).filter(EmailOTP.email == "dan@example.com").first())


if __name__ == "__main__":
    unittest.main()
