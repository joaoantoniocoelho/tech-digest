import json
import os
import runpy
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import httpx

runpy.run_path(str(Path(__file__).with_name("_bootstrap.py")))

from app import db, translation
from app.digest import render_text_digest, render_text_welcome
from app.email import digest_subject, render_html_digest, render_html_welcome


def answer(items):
    return httpx.Response(
        200,
        request=httpx.Request("POST", "https://example.org"),
        json={
            "output": [
                {"type": "reasoning"},
                {
                    "type": "message",
                    "content": [{"type": "output_text", "text": json.dumps({"items": items})}],
                },
            ]
        },
    )


class TranslationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.enterContext(patch.object(db, "DB_PATH", Path(tmp.name) / "test.db"))
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "CF_ACCOUNT_ID": "a" * 32,
                    "CF_WORKERS_AI_TOKEN": "fixture-token",
                    "PUBLIC_BASE_URL": "https://example.org",
                    "DIGEST_TRANSLATE": "1",
                },
            )
        )
        self.post = self.enterContext(patch("app.translation.httpx.post"))
        db.init_db()
        db.init_db()
        self.a = {
            "title": "Search with Luxir",
            "url": "https://example.org/article",
            "source": "Example",
            "published_at": datetime.now(timezone.utc).isoformat(),
            "feed_excerpt": "Luxir combines full-text and vector search in one open-source engine.",
            "why_interesting": "Developer tools",
            "topics": [],
            "relevance_score": 99,
        }
        db.save_article(self.a)
        self.a["id"] = 1
        self.item = {
            "id": 1,
            "title_pt_br": "Busca com Luxir",
            "summary_pt_br": "Busca textual & vetorial.",
            "summary_en": "Full-text and vector search.",
        }
        self.post.return_value = answer([self.item])

    def test_reuse_for_all_readers_archive_and_welcome(self):
        translation.enrich([self.a])
        translation.enrich([self.a])
        self.post.assert_called_once()
        payload = self.post.call_args.kwargs["json"]
        self.assertEqual(set(json.loads(payload["input"])[0]), {"title", "id", "excerpt"})
        self.assertEqual(self.a["title"], "Search with Luxir")
        self.assertIn("Busca com Luxir", digest_subject(articles=[self.a]))
        digest = {"articles": [self.a], "lookback_hours": 24}
        html = render_html_digest(digest)
        self.assertIn("Busca textual &amp; vetorial.", html)
        self.assertIn("Busca com Luxir", render_text_digest(digest))
        now = datetime.now(timezone.utc)
        db.mark_articles_delivered([1], now)
        saved = db.get_public_edition(now.date().isoformat())
        self.assertIsNotNone(saved)
        assert saved
        self.assertEqual(saved["articles"][0]["summary_en"], self.item["summary_en"])
        self.assertEqual(saved["articles"][0]["title"], self.a["title"])
        welcome = db.get_latest_edition()
        self.assertIn("Busca com Luxir", render_html_welcome(welcome))
        self.assertIn("Busca textual & vetorial.", render_text_welcome(welcome))

    def test_daily_limit_includes_errors(self):
        self.post.side_effect = httpx.ReadTimeout("timeout")
        for _ in range(3):
            translation.enrich([self.a])
        self.assertEqual(self.post.call_count, 2)
        self.assertNotIn("title_pt_br", self.a)
        self.assertIn(self.a["title"], digest_subject(articles=[self.a]))

    def test_bad_ids_or_invalid_json_leave_original(self):
        for obj in [
            answer([self.item, self.item]),
            answer([{**self.item, "id": 3}]),
            httpx.Response(200, text="oops", request=httpx.Request("POST", "https://example.org")),
        ]:
            self.post.return_value = obj
            with self.assertRaises(ValueError):
                translation.translate([self.a])

    def test_no_excerpt_no_summary_and_order_by_id(self):
        self.post.return_value = answer([{**self.item, "id": 2, "title_pt_br": "Outro"}, self.item])
        translation.enrich([self.a, {"id": 2, "title": "Other"}])
        self.assertEqual(self.a["title_pt_br"], "Busca com Luxir")
        self.post.return_value = answer([self.item])
        result = translation.translate([{**self.a, "feed_excerpt": None}])
        self.assertIsNone(result[0]["summary_pt_br"])
        self.assertIsNone(result[0]["summary_en"])

    def test_invalid_text_and_disabled_mode(self):
        self.post.return_value = answer([{**self.item, "title_pt_br": "<img src=x>"}])
        self.assertEqual(translation.translate([self.a]), [])
        self.post.reset_mock()
        with patch.dict(os.environ, {"DIGEST_TRANSLATE": "0"}):
            translation.enrich([self.a])
        self.post.assert_not_called()

    def test_single_batch_before_fanout(self):
        from app import send_digest

        subscribers = [
            {"email": f"reader{i}@example.org", "unsubscribe_token": str(i)} for i in range(3)
        ]
        self.enterContext(
            patch.object(send_digest, "list_active_subscribers", return_value=subscribers)
        )
        self.enterContext(
            patch.object(
                send_digest,
                "build_digest",
                return_value={"articles": [self.a], "lookback_hours": 24},
            )
        )
        self.enterContext(patch.object(send_digest, "revalidate_published_edition"))
        sender = self.enterContext(
            patch.object(send_digest, "send_email", return_value={"id": "fake"})
        )
        self.assertEqual(send_digest.send_daily_digest()["sent"], 3)
        self.post.assert_called_once()
        for call in sender.call_args_list:
            for field in ("subject", "text", "html_body"):
                self.assertIn("Busca com Luxir", call.kwargs[field])
