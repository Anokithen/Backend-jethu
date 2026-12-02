from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import secrets
from html import escape

from flask import current_app

from app.extensions import db
from app.models.email_code import EmailCode
from app.services.email_service import send_transactional_email

PURPOSE_VERIFY = "verify_email"
PURPOSE_RESET = "password_reset"


def _code_hash(user_id, purpose, code):
    message = f"{user_id}:{purpose}:{code}".encode()
    return hmac.new(current_app.config["JWT_SECRET_KEY"].encode(), message, hashlib.sha256).hexdigest()


def send_account_code(user, purpose):
    code = f"{secrets.randbelow(1_000_000):06d}"
    expires_minutes = current_app.config["EMAIL_OTP_EXPIRES_MINUTES"]
    EmailCode.query.filter_by(user_id=user.id, purpose=purpose).delete(synchronize_session=False)
    record = EmailCode(
        user_id=user.id,
        purpose=purpose,
        code_hash=_code_hash(user.id, purpose, code),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=expires_minutes),
    )
    db.session.add(record)
    db.session.commit()

    action = "verify your email address" if purpose == PURPOSE_VERIFY else "reset your password"
    subject = "Your Jethu Fashion verification code" if purpose == PURPOSE_VERIFY else "Reset your Jethu Fashion password"
    text = f"Hello {user.name},\n\nUse this code to {action}: {code}\n\nIt expires in {expires_minutes} minutes. If you did not request this, you can ignore this email."
    html = (
        f"<p>Hello {escape(user.name)},</p><p>Use this code to {action}:</p>"
        f"<p style='font-size:28px;font-weight:bold;letter-spacing:8px'>{code}</p>"
        f"<p>This code expires in {expires_minutes} minutes. If you did not request this, ignore this email.</p>"
    )
    send_transactional_email(user.email, user.name, subject, text, html)
    return expires_minutes


def verify_account_code(user, purpose, submitted_code):
    record = EmailCode.query.filter_by(user_id=user.id, purpose=purpose).order_by(EmailCode.created_at.desc()).first()
    if record is None:
        return False, "Request a new verification code."
    expiry = record.expires_at
    if expiry.tzinfo is None:
        expiry = expiry.replace(tzinfo=timezone.utc)
    if expiry <= datetime.now(timezone.utc):
        db.session.delete(record)
        db.session.commit()
        return False, "This code has expired. Request a new code."
    if record.attempts >= current_app.config["EMAIL_OTP_MAX_ATTEMPTS"]:
        db.session.delete(record)
        db.session.commit()
        return False, "Too many attempts. Request a new code."
    if not hmac.compare_digest(record.code_hash, _code_hash(user.id, purpose, submitted_code)):
        record.attempts += 1
        db.session.commit()
        return False, "The code is incorrect."
    db.session.delete(record)
    db.session.commit()
    return True, None
