from __future__ import annotations

import hashlib
import logging
import secrets
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from urllib.parse import quote

from ..config import settings
from ..database import db

logger = logging.getLogger(__name__)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def invitation_url(token: str) -> str:
    return f"{settings.app_public_url}/?invite={quote(token, safe='')}"


def send_invitation_email(email: str, full_name: str, role: str, url: str) -> bool:
    """Send an invitation if SMTP is configured. Never log the token or URL."""
    if not (settings.smtp_host and settings.smtp_from_email):
        return False
    message = EmailMessage()
    message["Subject"] = "Your Lifora account invitation"
    message["From"] = settings.smtp_from_email
    message["To"] = email
    message.set_content(
        f"Hello {full_name},\n\n"
        f"You have been invited to join Lifora as a {role.replace('_', ' ')}.\n"
        f"Use the secure, one-time link below to set your own password.\n\n"
        f"{url}\n\n"
        f"This link expires in {settings.invitation_expire_hours} hours. "
        "If you were not expecting this invitation, you can ignore this email.\n"
    )
    try:
        context = ssl.create_default_context()
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
            if settings.smtp_use_tls:
                server.starttls(context=context)
            if settings.smtp_username:
                server.login(settings.smtp_username, settings.smtp_password)
            server.send_message(message)
        return True
    except Exception as exc:  # SMTP failure must not discard the invitation.
        logger.warning("Lifora invitation email delivery failed (%s)", type(exc).__name__)
        return False


def create_invitation(
    *,
    email: str,
    full_name: str,
    role: str,
    patient_ids: list[str],
    invited_by: str,
    invitation_id: str | None = None,
) -> dict:
    token = secrets.token_urlsafe(36)
    now = now_utc()
    invitation_id = invitation_id or secrets.token_hex(16)
    document = {
        "invitation_id": invitation_id,
        "email": email,
        "username": email,
        "full_name": full_name,
        "role": role,
        "patient_ids": list(dict.fromkeys(patient_ids)),
        "invited_by": invited_by,
        "token_hash": token_digest(token),
        "status": "pending",
        "created_at": now,
        "expires_at": now + timedelta(hours=settings.invitation_expire_hours),
        "updated_at": now,
    }
    db.invitations.insert_one(document)
    url = invitation_url(token)
    sent = send_invitation_email(email, full_name, role, url)
    return {
        "invitation_id": invitation_id,
        "invitation_url": url,
        "email_sent": sent,
        "expires_at": document["expires_at"],
    }


def rotate_invitation(invitation: dict) -> dict:
    token = secrets.token_urlsafe(36)
    now = now_utc()
    url = invitation_url(token)
    db.invitations.update_one(
        {"invitation_id": invitation["invitation_id"], "status": "pending"},
        {
            "$set": {
                "token_hash": token_digest(token),
                "created_at": now,
                "updated_at": now,
                "expires_at": now + timedelta(hours=settings.invitation_expire_hours),
            }
        },
    )
    sent = send_invitation_email(invitation["email"], invitation.get("full_name", "there"), invitation["role"], url)
    return {
        "invitation_id": invitation["invitation_id"],
        "invitation_url": url,
        "email_sent": sent,
        "expires_at": now + timedelta(hours=settings.invitation_expire_hours),
    }
