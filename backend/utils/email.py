# backend/utils/email.py

import smtplib
from html import escape
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.utils import formataddr, formatdate, make_msgid
import os
from urllib.parse import urlsplit, urlunsplit
from dotenv import load_dotenv
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(dotenv_path=BASE_DIR / '.env')

MAIL_EMAIL    = os.getenv('MAIL_EMAIL')
MAIL_PASSWORD = os.getenv('MAIL_PASSWORD')
APP_PORT = int(os.getenv('APP_PORT', '8000'))
DEFAULT_FRONTEND_URL = f'http://127.0.0.1:{APP_PORT}/site'
FRONTEND_URL = os.getenv('FRONTEND_URL', DEFAULT_FRONTEND_URL).rstrip('/')
parsed_frontend_url = urlsplit(FRONTEND_URL)
if parsed_frontend_url.hostname in {'127.0.0.1', 'localhost'} and parsed_frontend_url.port != APP_PORT:
    FRONTEND_URL = urlunsplit((
        parsed_frontend_url.scheme,
        f'{parsed_frontend_url.hostname}:{APP_PORT}',
        parsed_frontend_url.path,
        parsed_frontend_url.query,
        parsed_frontend_url.fragment,
    )).rstrip('/')

def _mail_configured() -> bool:
    email = (os.getenv('MAIL_EMAIL') or '').strip()
    password = (os.getenv('MAIL_PASSWORD') or '').strip()
    if not email or not password:
        return False
    if 'your_email' in email.lower() or 'your_gmail_app_password' in password.lower():
        return False
    return True


def _send_email_message(to_email: str, subject: str, text_body: str, html_body: str) -> bool:
    if not _mail_configured():
        print("Email sending skipped: MAIL_EMAIL / MAIL_PASSWORD are not configured in backend/.env.")
        return False
    mail_email = os.getenv('MAIL_EMAIL', '').strip()
    # Strip spaces in case a 16-char Gmail App Password is pasted as "xxxx xxxx xxxx xxxx"
    mail_password = os.getenv('MAIL_PASSWORD', '').replace(' ', '').strip()

    msg = MIMEMultipart('alternative')
    msg['Subject']    = subject
    msg['From']       = formataddr(('Legal Aid Provider', mail_email))
    msg['To']         = to_email
    msg['Reply-To']   = mail_email
    msg['Date']       = formatdate(localtime=True)
    msg['Message-ID'] = make_msgid(domain=mail_email.split('@', 1)[-1] if '@' in mail_email else None)
    msg.attach(MIMEText(text_body, 'plain', 'utf-8'))
    msg.attach(MIMEText(html_body, 'html', 'utf-8'))

    try:
        with smtplib.SMTP_SSL('smtp.gmail.com', 465, timeout=20) as server:
            server.login(mail_email, mail_password)
            refused = server.sendmail(mail_email, [to_email], msg.as_string())
        if refused:
            print(f"Email rejected by SMTP server for recipient(s): {list(refused.keys())}")
            return False
        print(f"Email accepted by Gmail SMTP for {to_email} (subject: {subject})")
        return True
    except smtplib.SMTPAuthenticationError as e:
        print(f"SMTP authentication failed (code {e.smtp_code}). Check MAIL_EMAIL and 16-letter Gmail App Password.")
        return False
    except Exception as e:
        print(f"Email sending failed: {type(e).__name__}: {e}")
        return False


def send_signup_otp_email(to_email: str, otp_code: str, user_name: str, expires_minutes: int = 10) -> bool:
    """Send a 6-digit email verification OTP for new account signup."""
    safe_user_name = escape(user_name, quote=True)
    safe_otp = escape(otp_code, quote=True)

    text = f"""
Hi {user_name},

Welcome to Legal Aid Provider! Use the verification code below to finish creating your account:

    {otp_code}

This code expires in {expires_minutes} minutes.

If you did not try to create an account, you can safely ignore this email.

Legal Aid Provider Team
    """

    html = f"""
    <html>
    <body style="font-family: Inter, Segoe UI, sans-serif; background: #091020; color: #f1f5f9; padding: 40px;">
        <div style="max-width: 500px; margin: 0 auto; background: #131f38; border: 1px solid rgba(240,179,84,0.34); border-radius: 18px; padding: 40px;">
            <div style="text-align: center; margin-bottom: 26px;">
                <span style="display:inline-block; width:48px; height:48px; line-height:48px; border-radius:12px; background:linear-gradient(135deg,#f5c36b,#e09a2d); color:#0b1220; font-size:26px; font-weight:700;">§</span>
                <h1 style="font-family: Georgia, serif; color: #f0b354; margin-top: 12px; font-size: 26px;">Legal Aid Provider</h1>
            </div>
            <h2 style="color: #f1f5f9; margin-bottom: 14px; font-size: 20px;">Verify Your Email Address</h2>
            <p style="color: #cbd5e1; line-height: 1.7; font-size: 15px;">Hi {safe_user_name},</p>
            <p style="color: #cbd5e1; line-height: 1.7; font-size: 15px;">
                Enter this 6-digit verification code to complete your signup. It expires in
                <strong style="color: #f0b354;">{expires_minutes} minutes</strong>.
            </p>
            <div style="text-align: center; margin: 28px 0;">
                <div style="display:inline-block; background:#0f182c; border:1.5px solid rgba(240,179,84,0.45); border-radius:14px; padding:16px 34px; font-family:'Courier New',monospace; font-size:32px; font-weight:700; letter-spacing:10px; color:#f0b354;">
                    {safe_otp}
                </div>
            </div>
            <p style="color: #94a3b8; font-size: 13px; line-height: 1.7;">
                Do not share this code with anyone. If you did not request this signup, you can safely ignore this email.
            </p>
            <hr style="border: none; border-top: 1px solid rgba(148,163,184,0.18); margin: 24px 0;"/>
            <p style="color: #94a3b8; font-size: 12px; text-align: center;">
                Legal Aid Provider · For informational purposes only
            </p>
        </div>
    </body>
    </html>
    """

    return _send_email_message(
        to_email=to_email,
        subject='Your Legal Aid Provider Verification Code',
        text_body=text,
        html_body=html,
    )


def send_reset_email(to_email: str, reset_token: str, user_name: str):
    """
    Sends a password reset email to the user.

    Why we use Gmail SMTP:
    SMTP is the protocol for sending emails.
    Gmail provides a free SMTP server we can use
    to send emails directly from Python.
    """

    # The reset link — user clicks this to reset password
    reset_link = f"{FRONTEND_URL}/reset-password.html?token={reset_token}"
    safe_user_name = escape(user_name, quote=True)
    safe_reset_link = escape(reset_link, quote=True)

    # Plain text version
    text = f"""
Hi {user_name},

You requested a password reset for your Legal Aid Provider account.

Click the link below to reset your password:
{reset_link}

This link expires in 15 minutes.

If you did not request this, please ignore this email.

Legal Aid Provider Team
    """

    # HTML version — looks nicer in email client
    html = f"""
    <html>
    <body style="font-family: Inter, sans-serif; background: #070b14; color: #f0f4ff; padding: 40px;">
        <div style="max-width: 500px; margin: 0 auto; background: #101828; border: 1px solid rgba(232,184,75,0.25); border-radius: 16px; padding: 40px;">
            <div style="text-align: center; margin-bottom: 28px;">
                <span style="font-size: 36px;">⚖️</span>
                <h1 style="font-family: Georgia, serif; color: #e8b84b; margin-top: 10px;">Legal Aid Provider</h1>
            </div>
            <h2 style="color: #f0f4ff; margin-bottom: 16px;">Reset Your Password</h2>
            <p style="color: #6b7a99; line-height: 1.7;">Hi {safe_user_name},</p>
            <p style="color: #6b7a99; line-height: 1.7;">
                You requested a password reset. Click the button below to create a new password.
                This link expires in <strong style="color: #e8b84b;">15 minutes</strong>.
            </p>
            <div style="text-align: center; margin: 32px 0;">
                <a href="{safe_reset_link}"
                   style="background: linear-gradient(135deg, #e8b84b, #f5d07a);
                          color: #070b14; padding: 14px 32px; border-radius: 10px;
                          text-decoration: none; font-weight: 700; font-size: 15px;">
                    Reset Password
                </a>
            </div>
            <p style="color: #6b7a99; font-size: 13px; line-height: 1.7;">
                If you did not request this, please ignore this email.
                Your password will not change.
            </p>
            <hr style="border: none; border-top: 1px solid rgba(255,255,255,0.06); margin: 24px 0;"/>
            <p style="color: #6b7a99; font-size: 12px; text-align: center;">
                Legal Aid Provider · For informational purposes only
            </p>
        </div>
    </body>
    </html>
    """

    return _send_email_message(
        to_email=to_email,
        subject='Reset Your Legal Aid Provider Password',
        text_body=text,
        html_body=html,
    )
