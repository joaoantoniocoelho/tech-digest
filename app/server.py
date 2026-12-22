import hashlib
import hmac
import html
import json
import os
import signal
import threading
import time
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from app.db import (
    DB_PATH,
    get_connection,
    get_public_edition,
    init_db,
    list_public_editions,
)
from app.log import log_event, redact_text
from app.notify import notify_subscriber
from app.pipeline import start_job
from app.publication import site_url
from app.scheduler import Scheduler
from app.subscribers import (
    confirm_with_token,
    normalize_attribution,
    subscribe_email,
    subscriber_status,
    token_is_known,
    unsubscribe_with_token,
)
from app.webhooks import handle_event, signature_is_valid, webhook_secret
from app.welcome import queue_confirmation_email, queue_welcome_email

MAX_BODY_BYTES = 8192
MAX_WEBHOOK_BYTES = 65536
EDITIONS_PAGE_SIZE = 20
# Bounds the SQLite OFFSET; far beyond any realistic archive (20 editions/page).
MAX_EDITIONS_PAGE = 100_000
_JOBS = ("collect", "process", "send")
_DEFAULT_ORIGINS = (
    "https://digest.joaoac.com",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:8080",
    "http://127.0.0.1:8080",
)


class RateLimiter:
    def __init__(
        self,
        limit: int = 5,
        window_seconds: int = 600,
        global_limit: int = 60,
    ):
        self.limit = limit
        self.window_seconds = window_seconds
        self.global_limit = global_limit
        self._hits: dict[str, list[float]] = {}
        self._global: list[float] = []
        self._lock = threading.Lock()

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()
            self._global.clear()

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        window = self.window_seconds

        with self._lock:
            self._global = [stamp for stamp in self._global if now - stamp < window]
            hits = [stamp for stamp in self._hits.get(key, []) if now - stamp < window]
            if len(hits) >= self.limit or len(self._global) >= self.global_limit:
                self._hits[key] = hits
                return False

            hits.append(now)
            self._global.append(now)
            self._hits[key] = hits
            if len(self._hits) > 5000:
                self._hits = {
                    item_key: item_hits for item_key, item_hits in self._hits.items() if item_hits
                }
            return True


rate_limiter = RateLimiter()
# Per address: nobody can fill someone else's inbox by typing it in the form again and again.
confirmation_limiter = RateLimiter(limit=3, window_seconds=86400, global_limit=1000)


def allowed_origins() -> set[str]:
    raw = os.getenv("CORS_ALLOWED_ORIGINS", "").strip()
    if not raw:
        return set(_DEFAULT_ORIGINS)
    return {item.strip() for item in raw.split(",") if item.strip()}


def listen_port() -> int:
    raw = os.getenv("PORT", "8080").strip()
    try:
        port = int(raw)
    except ValueError as error:
        raise RuntimeError("PORT is not a valid integer") from error
    if not 1 <= port <= 65535:
        raise RuntimeError("PORT is not a valid integer")
    return port


def _tokens_match(provided: str, expected: str) -> bool:
    return hmac.compare_digest(
        hashlib.sha256(provided.encode()).digest(),
        hashlib.sha256(expected.encode()).digest(),
    )


def _database_ok() -> bool:
    try:
        with get_connection() as connection:
            connection.execute("SELECT 1").fetchone()
        return True
    except Exception as error:
        log_event(
            "health_error",
            error=redact_text(f"{type(error).__name__}: {error}"),
        )
        return False


def _page(
    title: str,
    message: str,
    action: str | None = None,
    button: str = "",
) -> str:
    # Same look as the emails that link here (app/email.py).
    control = (
        f'<form method="post" action="{html.escape(action, quote=True)}">'
        f'<button type="submit">{html.escape(button)}</button></form>'
        if action
        else f'<a href="{html.escape(site_url(), quote=True)}/">ir para o tech digest</a>'
    )

    return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<meta name="referrer" content="no-referrer">
<title>{html.escape(title)} · tech digest</title>
<style>
body {{ margin:0; background:#f5f5f7; color:#1d1d1f; font-family:-apple-system, \
BlinkMacSystemFont, "Helvetica Neue", Helvetica, Arial, sans-serif; }}
main {{ box-sizing:border-box; width:min(520px, calc(100% - 32px)); margin:96px auto; \
padding:48px clamp(24px, 6vw, 48px); background:linear-gradient(#c4fa45 8px, #fff 8px); \
border-radius:14px; text-align:center; }}
.brand {{ font-size:20px; font-weight:800; letter-spacing:-0.04em; }}
h1 {{ margin:28px 0 12px; font-size:32px; line-height:1.15; letter-spacing:-0.03em; }}
p {{ margin:0 0 28px; color:#424245; font-size:17px; line-height:1.5; }}
form {{ margin:0; }}
button {{ min-height:48px; padding:0 26px; border:0; border-radius:999px; \
background:#c4fa45; color:#1d1d1f; font-family:inherit; font-size:17px; font-weight:700; \
cursor:pointer; }}
button:focus-visible, a:focus-visible {{ outline:2px solid #1d1d1f; outline-offset:3px; }}
a {{ color:#1d1d1f; font-weight:700; text-underline-offset:3px; }}
</style>
</head>
<body>
<main>
<div class="brand">tech digest</div>
<h1>{html.escape(title)}</h1>
<p>{html.escape(message)}</p>
{control}
</main>
</body>
</html>
"""


def _confirmed_page() -> str:
    return _page(
        "inscrição confirmada",
        "pronto. a próxima edição chega às 7h de Brasília.",
    )


class DigestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def version_string(self) -> str:
        return "tech-digest"

    def log_message(self, fmt, *args) -> None:
        return

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_OPTIONS(self) -> None:
        self._dispatch("OPTIONS")

    def _dispatch(self, method: str) -> None:
        self.close_connection = True
        self._responded = False
        try:
            self._route(method)
        except Exception as error:
            log_event(
                "http_error",
                error=redact_text(f"{type(error).__name__}: {error}"),
            )
            if not self._responded:
                self._reply(500, {"ok": False})

    def _route(self, method: str) -> None:
        path = self._request_path()

        if method == "OPTIONS":
            self._reply(204, b"")
            return

        if path == "/health" and method == "GET":
            if _database_ok():
                self._reply(200, {"ok": True})
            else:
                self._reply(503, {"ok": False})
            return

        if path == "/subscribe" and method == "POST":
            self._subscribe()
            return

        if path == "/digests" and method == "GET":
            self._list_editions()
            return

        if path.startswith("/digests/") and method == "GET":
            edition_date = path.removeprefix("/digests/")
            try:
                parsed = date.fromisoformat(edition_date)
            except ValueError:
                self._reply(404, {"ok": False})
                return
            if parsed.isoformat() != edition_date:
                self._reply(404, {"ok": False})
                return
            edition = get_public_edition(edition_date)
            if edition is None:
                self._reply(404, {"ok": False})
                return
            self._reply(200, edition)
            return

        if path.startswith(("/unsubscribe/", "/confirm/")):
            self._route_token_page(method, path)
            return

        if path == "/webhooks/resend" and method == "POST":
            self._resend_event()
            return

        if path.startswith("/jobs/"):
            job = path.removeprefix("/jobs/")
            if method == "POST" and job in _JOBS:
                self._start_job(job)
                return

        self._reply(404, {"ok": False})

    def _route_token_page(self, method: str, path: str) -> None:
        _, page, token = path.split("/", 2)
        handlers = {
            ("GET", "unsubscribe"): self._unsubscribe_page,
            ("POST", "unsubscribe"): self._unsubscribe,
            ("GET", "confirm"): self._confirm_page,
            ("POST", "confirm"): self._confirm,
        }
        handler = handlers.get((method, page))
        if handler is None or "/" in token:
            self._reply(404, {"ok": False})
            return
        handler(token)

    def _list_editions(self) -> None:
        page = self._requested_page()
        if page is None:
            self._reply(400, {"ok": False})
            return

        rows = list_public_editions(
            limit=EDITIONS_PAGE_SIZE + 1,
            offset=(page - 1) * EDITIONS_PAGE_SIZE,
        )
        self._reply(
            200,
            {
                "editions": rows[:EDITIONS_PAGE_SIZE],
                "page": page,
                "has_more": len(rows) > EDITIONS_PAGE_SIZE,
            },
        )

    def _requested_page(self) -> int | None:
        query = parse_qs(urlsplit(self.path).query, keep_blank_values=True)
        values = query.get("page")
        if values is None:
            return 1
        if len(values) != 1:
            return None
        raw = values[0]
        if not raw.isascii() or not raw.isdigit() or raw.startswith("0"):
            return None
        if len(raw) > len(str(MAX_EDITIONS_PAGE)):
            return None
        page = int(raw)
        return page if page <= MAX_EDITIONS_PAGE else None

    def _subscribe(self) -> None:
        if not rate_limiter.allow(self._client_ip()):
            self._reply(429, {"ok": False})
            return

        payload, status = self._read_json()
        if status is not None:
            self._reply(status, {"ok": False})
            return

        try:
            subscriber = subscribe_email(
                payload.get("email"),
                normalize_attribution(payload),
            )
        except ValueError:
            self._reply(400, {"ok": False})
            return

        self._reply(200, {"ok": True})
        # Same answer either way, so the form never tells who is already subscribed.
        if subscriber and confirmation_limiter.allow(subscriber["email"]):
            queue_confirmation_email(subscriber)

    def _reply_page(self, status: int, page: str) -> None:
        self._reply(status, page, content_type="text/html; charset=utf-8")

    def _invalid_confirmation(self) -> None:
        self._reply_page(
            404,
            _page(
                "link inválido",
                "este link de confirmação não vale mais. faça a inscrição de novo no site.",
            ),
        )

    # The link opens a page and the button confirms: scanners that open every link in an
    # email must not be able to confirm on someone's behalf.
    def _confirm_page(self, token: str) -> None:
        status = subscriber_status(token)
        if status == "active":
            self._reply_page(200, _confirmed_page())
            return
        if status != "pending":
            self._invalid_confirmation()
            return

        self._reply_page(
            200,
            _page(
                "falta só confirmar",
                "confirme para receber o tech digest todo dia às 7h de Brasília.",
                action=f"/confirm/{token}",
                button="confirmar inscrição",
            ),
        )

    def _confirm(self, token: str) -> None:
        self._drain_body()
        subscriber = confirm_with_token(token)
        if not subscriber:
            self._invalid_confirmation()
            return

        self._reply_page(200, _confirmed_page())
        if subscriber["action"] != "unchanged":
            notify_subscriber(subscriber["action"], subscriber["email"])
            queue_welcome_email(subscriber)

    def _resend_event(self) -> None:
        secret = webhook_secret()
        if not secret:
            self._reply(404, {"ok": False})
            return

        body = self._read_body(MAX_WEBHOOK_BYTES)
        if body is None:
            self._reply(413, {"ok": False})
            return
        if not signature_is_valid(secret, dict(self.headers.items()), body):
            self._reply(401, {"ok": False})
            return

        try:
            changed = handle_event(body)
        except ValueError:
            self._reply(400, {"ok": False})
            return

        self._reply(200, {"ok": True})
        for status, email in changed:
            notify_subscriber(status, email)

    def _unsubscribe_page(self, token: str) -> None:
        if not token_is_known(token):
            self._reply(
                404,
                _page(
                    "link inválido",
                    "este link de cancelamento não é válido.",
                ),
                content_type="text/html; charset=utf-8",
            )
            return

        self._reply(
            200,
            _page(
                "cancelar inscrição",
                "confirme se quer parar de receber o tech digest.",
                action=f"/unsubscribe/{token}",
                button="cancelar inscrição",
            ),
            content_type="text/html; charset=utf-8",
        )

    def _unsubscribe(self, token: str) -> None:
        # Also the inbox's one-click button, which POSTs a small form (RFC 8058).
        self._drain_body()
        result = unsubscribe_with_token(token)
        if not result:
            self._reply(
                404,
                _page(
                    "link inválido",
                    "este link de cancelamento não é válido.",
                ),
                content_type="text/html; charset=utf-8",
            )
            return

        self._reply(
            200,
            _page(
                "inscrição cancelada",
                "você não receberá mais o tech digest.",
            ),
            content_type="text/html; charset=utf-8",
        )
        if result["status"] == "unsubscribed":
            notify_subscriber("unsubscribed", result["email"])

    def _start_job(self, job: str) -> None:
        authorization = _job_authorization(self.headers.get("Authorization", ""))
        if authorization == "disabled":
            self._reply(404, {"ok": False})
            return
        if authorization != "ok":
            self._reply(401, {"ok": False})
            return

        try:
            outcome = start_job(job)
        except KeyError:
            self._reply(404, {"ok": False})
            return

        if outcome == "busy":
            self._reply(409, {"ok": False})
            return

        self._reply(202, {"ok": True, "job": job})

    def _read_body(self, limit: int) -> bytes | None:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None
        if not 0 <= length <= limit:
            return None
        return self.rfile.read(length)

    def _drain_body(self) -> None:
        # Closing a connection with unread bytes resets it, and the client may lose the answer.
        self._read_body(MAX_BODY_BYTES)

    def _read_json(self):
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            return None, 400

        try:
            length = int(raw_length)
        except ValueError:
            return None, 400

        if length < 0 or length > MAX_BODY_BYTES:
            return None, 413

        content_type = self.headers.get("Content-Type", "")
        if "application/json" not in content_type.lower():
            return None, 400

        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None, 400

        if not isinstance(payload, dict):
            return None, 400

        return payload, None

    def _request_path(self) -> str:
        path = urlsplit(self.path).path or "/"
        if len(path) > 1:
            path = path.rstrip("/")
        return path

    def _client_ip(self) -> str:
        forwarded = self.headers.get("X-Forwarded-For", "")
        parts = [part.strip() for part in forwarded.split(",") if part.strip()]
        if parts:
            return parts[-1][:128]
        return self.client_address[0] if self.client_address else ""

    def _write_cors(self) -> None:
        self.send_header("Vary", "Origin")
        origin = self.headers.get("Origin", "")
        if origin in allowed_origins():
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header(
                "Access-Control-Allow-Methods",
                "GET, POST, OPTIONS",
            )
            self.send_header(
                "Access-Control-Allow-Headers",
                "Content-Type, Authorization",
            )
            self.send_header("Access-Control-Max-Age", "600")

    def _reply(
        self,
        status: int,
        payload,
        content_type: str = "application/json; charset=utf-8",
    ) -> None:
        if isinstance(payload, bytes):
            body = payload
        elif isinstance(payload, str):
            body = payload.encode("utf-8")
        else:
            body = json.dumps(payload).encode("utf-8")

        self._responded = True
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self._write_cors()
        self.end_headers()
        if body:
            self.wfile.write(body)
        self._access(status)

    def _access(self, status: int) -> None:
        path = self._request_path()
        for page in ("/unsubscribe", "/confirm"):
            if path.startswith(f"{page}/"):
                path = page
        log_event(
            "http",
            method=self.command,
            path=path,
            status=status,
        )


def _job_authorization(header: str) -> str:
    expected = os.getenv("DIGEST_JOB_TOKEN", "").strip()
    if not expected:
        return "disabled"
    if not header.startswith("Bearer "):
        return "unauthorized"
    provided = header.removeprefix("Bearer ").strip()
    if not provided or not _tokens_match(provided, expected):
        return "unauthorized"
    return "ok"


def create_server(host: str = "0.0.0.0", port: int | None = None):
    init_db()
    listen = listen_port() if port is None else port
    return ThreadingHTTPServer((host, listen), DigestHandler)


def main() -> None:
    port = listen_port()
    server = create_server("0.0.0.0", port)
    log_event(
        "server_start",
        host="0.0.0.0",
        port=port,
        db_path=str(DB_PATH),
    )
    scheduler = Scheduler()
    scheduler.start()

    def stop(signum, _frame) -> None:
        log_event("shutdown", signal=signum)
        scheduler.stop()
        threading.Thread(
            target=server.shutdown,
            name="http-shutdown",
            daemon=True,
        ).start()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    try:
        server.serve_forever()
    finally:
        server.server_close()
        log_event("server_stop")


if __name__ == "__main__":
    main()
