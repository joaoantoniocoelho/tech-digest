import threading
from collections.abc import Callable

from app.db import get_latest_edition
from app.digest import load_digest_config, render_text_welcome
from app.email import (
    CONFIRMATION_SUBJECT,
    WELCOME_SUBJECT,
    one_click_headers,
    render_html_confirmation,
    render_html_welcome,
    render_text_confirmation,
    send_email,
)
from app.log import log_event, redact_email, redact_text
from app.subscribers import confirm_url, one_click_unsubscribe_url, unsubscribe_url


def _deliver(event: str, subscriber: dict, build: Callable[[], dict]) -> bool:
    recipient = redact_email(subscriber["email"])

    try:
        result = send_email(to=[subscriber["email"]], **build())
    except Exception as error:
        log_event(
            event,
            status="error",
            recipient=recipient,
            error=redact_text(f"{type(error).__name__}: {error}"),
        )
        return False

    log_event(event, status="ok", recipient=recipient, resend_id=result.get("id", ""))
    return True


def _confirmation(subscriber: dict) -> dict:
    link = confirm_url(subscriber["unsubscribe_token"])
    return {
        "subject": CONFIRMATION_SUBJECT,
        "html_body": render_html_confirmation(link),
        "text": render_text_confirmation(link),
    }


def _welcome(subscriber: dict) -> dict:
    config = load_digest_config()
    show_score = config.get("show_score", False)
    show_topics = config.get("show_topics", False)
    edition = get_latest_edition()
    if edition:
        edition["lookback_hours"] = config.get("lookback_hours", 24)
    token = subscriber["unsubscribe_token"]
    link = unsubscribe_url(token)
    return {
        "subject": WELCOME_SUBJECT,
        "html_body": render_html_welcome(
            edition=edition,
            show_score=show_score,
            show_topics=show_topics,
            unsubscribe_url=link,
        ),
        "text": render_text_welcome(
            edition=edition,
            show_score=show_score,
            show_topics=show_topics,
            unsubscribe_url=link,
        ),
        "headers": one_click_headers(one_click_unsubscribe_url(token)),
    }


def send_confirmation_email(subscriber: dict) -> bool:
    return _deliver("confirmation_send", subscriber, lambda: _confirmation(subscriber))


def send_welcome_email(subscriber: dict) -> bool:
    return _deliver("welcome_send", subscriber, lambda: _welcome(subscriber))


def _queue(target: Callable[[dict], bool], subscriber: dict, name: str) -> threading.Thread:
    thread = threading.Thread(target=target, args=(subscriber,), name=name, daemon=True)
    thread.start()
    return thread


def queue_confirmation_email(subscriber: dict) -> threading.Thread:
    return _queue(send_confirmation_email, subscriber, "confirmation-email")


def queue_welcome_email(subscriber: dict) -> threading.Thread:
    return _queue(send_welcome_email, subscriber, "welcome-email")
