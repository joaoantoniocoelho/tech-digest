import base64
import hashlib
import hmac
import json
import os
import runpy
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from http.client import HTTPConnection
from io import StringIO
from pathlib import Path
from unittest.mock import patch

runpy.run_path(str(Path(__file__).with_name("_bootstrap.py")))

from app import db
from app.server import MAX_WEBHOOK_BYTES, create_server
from app.subscribers import confirm_with_token, subscribe_email
from app.webhooks import signature_is_valid

KEY = b"a-test-key-of-some-length"
SECRET = "whsec_" + base64.b64encode(KEY).decode()
SENDER = "Tech Digest <digest@digest.example.com>"


def _signed(body, message_id="msg_1", timestamp=None, key=KEY):
    timestamp = str(int(time.time()) if timestamp is None else timestamp)
    signed = f"{message_id}.{timestamp}.".encode() + body
    signature = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode()
    return {
        "svix-id": message_id,
        "svix-timestamp": timestamp,
        "svix-signature": f"v1,{signature}",
    }


class SignatureTestCase(unittest.TestCase):
    def test_known_signature(self):
        # Test vector from the Svix documentation.
        headers = {
            "Svix-Id": "msg_p5jXN8AQM9LWM0D4loKWxJek",
            "Svix-Timestamp": "1614265330",
            "Svix-Signature": "v1,g0hM9SsE+OTPJTGt/tmIKtSyZlE3uFJELVlNIOLJ1OE=",
        }
        secret = "whsec_MfKQ9r8GKYqrTwjUPD8ILPZIo2LaLaSw"
        body = b'{"test": 2432232314}'
        self.assertTrue(signature_is_valid(secret, headers, body, now=1614265330))
        self.assertFalse(signature_is_valid(secret, headers, body + b" ", now=1614265330))

    def test_rejects_what_was_not_signed_now_with_our_secret(self):
        body = b"{}"
        good = _signed(body)
        self.assertTrue(signature_is_valid(SECRET, good, body))
        self.assertFalse(signature_is_valid(SECRET, {}, body))
        self.assertFalse(signature_is_valid(SECRET, _signed(body, key=b"other"), body))
        self.assertFalse(signature_is_valid(SECRET, _signed(body, timestamp=1), body))
        self.assertFalse(signature_is_valid("not base64!", good, body))
        self.assertFalse(signature_is_valid("whsec_", good, body))
        self.assertFalse(signature_is_valid(SECRET, {**good, "svix-signature": "v1,é"}, body))
        rotated = {**good, "svix-signature": "v1,b2xk " + good["svix-signature"]}
        self.assertTrue(signature_is_valid(SECRET, rotated, body))


class ResendWebhookTestCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.alerts = []
        self.output = StringIO()
        for patcher in (
            patch.object(db, "DB_PATH", Path(directory.name) / "digest.db"),
            patch.dict(os.environ, {"RESEND_WEBHOOK_SECRET": SECRET, "RESEND_FROM": SENDER}),
            patch(
                "app.server.notify_subscriber", side_effect=lambda *args: self.alerts.append(args)
            ),
            redirect_stdout(self.output),
        ):
            patcher.__enter__()
            self.addCleanup(patcher.__exit__, None, None, None)

        self.server = create_server("127.0.0.1", 0)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 2)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        confirm_with_token(subscribe_email("reader@example.com")["unsubscribe_token"])

    def post(self, body, headers=None):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        connection = HTTPConnection("127.0.0.1", self.server.server_address[1], timeout=5)
        connection.request(
            "POST", "/webhooks/resend", body, _signed(body) if headers is None else headers
        )
        response = connection.getresponse()
        response.read()
        connection.close()
        return response.status

    def status(self):
        with db.get_connection() as connection:
            return connection.execute("SELECT status FROM subscribers").fetchone()["status"]

    @staticmethod
    def event(name, sender=SENDER, to="reader@example.com", **data):
        return {"type": name, "data": {"from": sender, "to": [to], **data}}

    def test_events_that_stop_the_sending(self):
        cases = (
            (self.event("email.bounced", bounce={"type": "Permanent"}), "bounced"),
            (self.event("email.suppressed", suppressed={"type": "OnAccountList"}), "bounced"),
            (self.event("email.complained", to="Reader@Example.com"), "complained"),
        )
        for event, expected in cases:
            with self.subTest(event=event["type"]):
                confirm_with_token(
                    (subscribe_email("reader@example.com") or {}).get("unsubscribe_token", "")
                )
                self.assertEqual(self.status(), "active")
                self.assertEqual(self.post(event), 200)
                self.assertEqual(self.status(), expected)
                # Resend repeats deliveries; the second one is a no-op.
                self.assertEqual(self.post(event), 200)

        deadline = time.monotonic() + 2
        while len(self.alerts) < 3 and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual([status for status, _email in self.alerts], [c[1] for c in cases])
        self.assertNotIn("reader@example.com", self.output.getvalue())

    def test_events_that_change_nothing(self):
        for event in (
            self.event("email.bounced", bounce={"type": "Temporary"}),
            self.event("email.bounced"),
            self.event("email.delivered"),
            self.event("email.complained", sender="Other <hi@other.example>"),
            self.event("email.complained", to="stranger@example.com"),
            self.event("email.complained", to="not an email"),
        ):
            with self.subTest(event=event):
                self.assertEqual(self.post(event), 200)
                self.assertEqual(self.status(), "active")

    def test_refuses_forged_broken_and_oversized_requests(self):
        event = self.event("email.complained")
        self.assertEqual(self.post(event, headers={}), 401)
        self.assertEqual(self.post(b"not json"), 400)
        self.assertEqual(self.post(b"[]"), 400)
        self.assertEqual(self.post(b"{}", {"Content-Length": str(MAX_WEBHOOK_BYTES + 1)}), 413)
        self.assertEqual(self.status(), "active")

    def test_is_off_without_a_secret(self):
        with patch.dict(os.environ, {"RESEND_WEBHOOK_SECRET": ""}):
            self.assertEqual(self.post(self.event("email.complained")), 404)
        self.assertEqual(self.status(), "active")


if __name__ == "__main__":
    unittest.main()
