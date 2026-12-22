"""Delivery events from Resend: stop sending to addresses that bounce or complain."""

import base64
import binascii
import hashlib
import hmac
import json
import os
import time
from collections.abc import Mapping
from email.utils import parseaddr

from app.email import sender_address
from app.log import log_event, redact_email
from app.subscribers import stop_sending

SIGNATURE_TOLERANCE_SECONDS = 300


def webhook_secret() -> str:
    return os.getenv("RESEND_WEBHOOK_SECRET", "").strip()


def signature_is_valid(
    secret: str,
    headers: Mapping[str, str],
    body: bytes,
    now: float | None = None,
) -> bool:
    """Check the Svix signature Resend puts on every webhook."""
    # Proxies may change the case of header names.
    values = {name.lower(): value for name, value in headers.items()}
    message_id = values.get("svix-id", "")
    timestamp = values.get("svix-timestamp", "")
    signatures = values.get("svix-signature", "")

    if not (message_id and signatures and timestamp.isascii() and timestamp.isdigit()):
        return False

    now = time.time() if now is None else now
    if abs(now - int(timestamp)) > SIGNATURE_TOLERANCE_SECONDS:
        return False

    try:
        key = base64.b64decode(secret.removeprefix("whsec_"), validate=True)
    except (binascii.Error, ValueError):
        return False
    if not key:
        return False

    signed = f"{message_id}.{timestamp}.".encode() + body
    expected = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest())

    # More than one signature arrives while the secret is being rotated.
    return any(
        version == "v1" and hmac.compare_digest(signature.encode(), expected)
        for version, _, signature in (item.partition(",") for item in signatures.split())
    )


def _stop_status(event: str, data: dict) -> str | None:
    if event == "email.complained":
        return "complained"
    if event == "email.suppressed":
        return "bounced"
    if event == "email.bounced":
        # A temporary bounce (full mailbox, server down) may work tomorrow.
        bounce = data.get("bounce")
        if isinstance(bounce, dict) and bounce.get("type") == "Permanent":
            return "bounced"
    return None


def handle_event(body: bytes) -> list[tuple[str, str]]:
    """Apply one verified event. Returns the (status, email) pairs that changed."""
    payload = json.loads(body.decode("utf-8"))
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
        raise ValueError("invalid event")

    data = payload["data"]
    status = _stop_status(str(payload.get("type")), data)
    if status is None:
        return []

    # The webhook covers the whole Resend account; other projects' emails are not ours.
    if parseaddr(str(data.get("from") or ""))[1].lower() != sender_address():
        return []

    recipients = data.get("to")
    changed = []
    for recipient in recipients if isinstance(recipients, list) else [recipients]:
        try:
            stopped = stop_sending(recipient, status)
        except ValueError:
            continue
        if stopped:
            email = str(recipient).strip().lower()
            changed.append((status, email))
            log_event("subscriber_stopped", status=status, recipient=redact_email(email))

    return changed
