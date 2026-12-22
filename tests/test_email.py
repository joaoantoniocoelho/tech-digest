import os
import runpy
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, patch

import httpx
import yaml

runpy.run_path(str(Path(__file__).with_name("_bootstrap.py")))

from app.digest import render_text_digest
from app.email import (
    _TOPICS,
    DEFAULT_FROM,
    EmailSendError,
    digest_preheader,
    digest_subject,
    render_html_digest,
    send_email,
)
from app.log import redact_text
from app.send_digest import ROUND_WAITS, send_daily_digest

SENT_AT = datetime(
    2026,
    9,
    22,
    18,
    54,
    tzinfo=timezone(timedelta(hours=-3)),
)


def _digest():
    return {
        "lookback_hours": 24,
        "articles": [
            {
                "id": 7,
                "title": "Tom & Jerry <script>",
                "relevance_score": 87,
                "why_interesting": ("AI agents · Developer tools"),
                "source": "Example Feed",
                "topics": ["Compiler design"],
                "url": "https://example.com/a?b=1&c=2",
                "published_at": ("2026-09-22T15:00:00+00:00"),
            }
        ],
    }


class RenderHtmlDigestTestCase(unittest.TestCase):
    def test_theme_and_article_content(self):
        html = render_html_digest(
            digest=_digest(),
            show_score=True,
            show_topics=True,
            sent_at=SENT_AT,
        )

        for color in (
            "#f5f5f7",
            "#ffffff",
            "#1d1d1f",
            "#424245",
            "#606065",
            "#68686e",
        ):
            self.assertIn(color, html)
        for old_color in ("#f4f4f5", "#18181b", "#1f6a88", "#64a9ca"):
            self.assertNotIn(old_color, html)
        self.assertIn('bgcolor="#f5f5f7"', html)
        self.assertIn('bgcolor="#ffffff"', html)
        self.assertIn("border-radius:14px", html)
        self.assertIn('lang="pt-BR"', html)
        self.assertIn("https://digest.joaoac.com/digest.png", html)
        self.assertIn("Helvetica Neue", html)
        self.assertNotIn("Georgia", html)
        self.assertNotIn("fonts.googleapis.com", html)
        self.assertIn(">tech digest</span>", html)
        self.assertIn(">terça, 22 set</td>", html)
        self.assertIn(">terça-feira, 22 de setembro de 2026&#847;", html)
        self.assertIn('bgcolor="#c4fa45"', html)
        self.assertIn(">ler em example.com&nbsp;&rarr;</a>", html)
        self.assertIn("tech digest, por joão coelho", html)
        self.assertIn("Tom &amp; Jerry &lt;script&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertIn(
            'href="https://example.com/a?b=1&amp;c=2"',
            html,
        )
        self.assertIn(
            "Example Feed · 22 set · agentes de IA · ferramentas para devs · "
            "Compiler design · nota 87",
            html,
        )
        self.assertIn('href="https://x.com/techdigestbr"', html)
        self.assertIn('href="https://digest.joaoac.com"', html)
        self.assertNotIn('href="https://joaoac.com"', html)
        self.assertNotIn("x.com/joao", html)
        self.assertNotIn("unsubscribe", html)

    def test_light_only_without_dark_styles(self):
        html = render_html_digest(digest=_digest(), sent_at=SENT_AT)

        self.assertIn('name="color-scheme" content="light"', html)
        self.assertIn('name="supported-color-schemes" content="light"', html)
        self.assertNotIn("prefers-color-scheme", html)
        self.assertNotIn("light dark", html)

    def test_copy_is_lowercase(self):
        html = render_html_digest(
            digest=_digest(),
            sent_at=SENT_AT,
            unsubscribe_url="https://digest.joaoac.com/unsubscribe/tok",
        )

        for label in (
            ">compartilhe esta edição</p>",
            "conhece alguém que ia gostar de saber disso? encaminhe este e-mail.",
            ">link da edição</a>",
            ">linkedin</a>",
            ">edições anteriores</a>",
            ">cancelar inscrição</a>",
        ):
            self.assertIn(label, html)
        for old_label in ("TECH DIGEST", "Curated by", "Share this digest", "Unsubscribe"):
            self.assertNotIn(old_label, html)

    def test_hides_score_topics_and_empty_why(self):
        digest = _digest()
        digest["articles"][0]["why_interesting"] = "   "
        digest["articles"].append(
            {
                "title": "Second",
                "relevance_score": 70,
                "why_interesting": "",
                "source": "Other",
                "topics": ["Databases"],
                "url": "not-a-url",
                "published_at": "not a date",
            }
        )

        html = render_html_digest(
            digest=digest,
            show_score=False,
            show_topics=False,
            sent_at=SENT_AT,
        )

        self.assertNotIn("Score 87", html)
        self.assertNotIn("Compiler design", html)
        self.assertNotIn("Databases", html)
        self.assertNotIn(">Why<", html)
        self.assertIn("Example Feed · 22 set</p>", html)
        self.assertIn(">Second</h2>", html)
        self.assertIn(">02</td>", html)
        self.assertNotIn(">Second</a>", html)

    def test_subject_without_articles_uses_send_date(self):
        self.assertEqual(
            digest_subject(SENT_AT),
            "Tech Digest, 22 de setembro de 2026",
        )
        self.assertEqual(
            digest_subject(SENT_AT, [{"title": "  "}]),
            "Tech Digest, 22 de setembro de 2026",
        )

    def test_subject_is_the_news_itself(self):
        lead = {"title": "Taking over US Treasury subdomains for $3"}

        for others in ([], [{"title": "Other"}], [{"title": "Other"}] * 4):
            self.assertEqual(digest_subject(SENT_AT, [lead, *others]), lead["title"])

    def test_subject_uses_the_translated_title(self):
        story = {"title": "Azure is down", "title_pt_br": "Azure está fora do ar"}

        self.assertEqual(digest_subject(SENT_AT, [story]), "Azure está fora do ar")

    def test_subject_shortens_a_long_title_on_a_word(self):
        title = "We promoted developers into architects without informing them, " + "again " * 10

        subject = digest_subject(SENT_AT, [{"title": title}])

        self.assertLessEqual(len(subject), 90)
        self.assertTrue(subject.endswith("again…"))

    def test_subject_shortens_a_title_without_spaces(self):
        self.assertEqual(digest_subject(SENT_AT, [{"title": "x" * 100}]), "x" * 89 + "…")

    def test_preheader_tells_what_else_is_inside(self):
        stories = [{"title": "Lead"}, {"title": "Two"}, {"title": "Three", "title_pt_br": "Três"}]

        self.assertEqual(digest_preheader(stories), "E mais: Two · Três")
        self.assertEqual(digest_preheader(stories[:1]), "")
        html = render_html_digest(
            digest={
                "lookback_hours": 24,
                "articles": [{**_digest()["articles"][0], **s} for s in stories],
            },
            sent_at=SENT_AT,
        )
        self.assertIn(">E mais: Two · Três&#847;", html)

    def test_first_story_is_featured_when_there_are_several(self):
        digest = _digest()
        digest["articles"].append({**digest["articles"][0], "id": 8, "title": "Second"})

        html = render_html_digest(digest=digest, sent_at=SENT_AT)
        text = render_text_digest(digest=digest, show_score=False, show_topics=False)

        self.assertEqual(html.count("destaque do dia"), 1)
        self.assertLess(html.index("destaque do dia"), html.index("Tom &amp; Jerry"))
        self.assertEqual(html.count("<h1"), 1)
        self.assertIn("border-top:1px solid #e5e5ea;", html)
        self.assertLess(html.index("Tom &amp; Jerry"), html.index(">e mais</p>"))
        self.assertLess(html.index(">e mais</p>"), html.index("Second</a></h2>"))
        self.assertIn("destaque do dia\n1. Tom & Jerry <script>", text)
        self.assertEqual(text.count("destaque do dia"), 1)

    def test_a_single_story_has_no_pick_label(self):
        html = render_html_digest(digest=_digest(), sent_at=SENT_AT)
        text = render_text_digest(digest=_digest(), show_score=False, show_topics=False)

        self.assertNotIn("destaque do dia", html)
        self.assertNotIn("destaque do dia", text)
        self.assertNotIn(">e mais</p>", html)

    def test_a_lead_without_a_link_has_no_button(self):
        digest = _digest()
        digest["articles"][0]["url"] = "not-a-url"

        html = render_html_digest(digest=digest, sent_at=SENT_AT)

        self.assertIn("Tom &amp; Jerry &lt;script&gt;</h1>", html)
        self.assertNotIn(">ler em", html)


class TopicNamesTestCase(unittest.TestCase):
    def test_every_interest_label_has_a_portuguese_name(self):
        with open("config/interests.yaml") as file:
            config = yaml.safe_load(file)

        def labels(node):
            if isinstance(node, dict):
                if isinstance(node.get("label"), str):
                    yield node["label"]
                for value in node.values():
                    yield from labels(value)
            elif isinstance(node, list):
                for value in node:
                    yield from labels(value)

        found = set(labels(config))
        self.assertTrue(found)
        self.assertEqual(sorted(found - set(_TOPICS)), [])


class ShareDigestTestCase(unittest.TestCase):
    def test_html_links_to_utc_edition_with_refs(self):
        html = render_html_digest(digest=_digest(), sent_at=SENT_AT)

        self.assertIn("compartilhe esta edição", html)
        edition = "https://digest.joaoac.com/digest/2026-09-22"
        self.assertIn(f'href="{edition}?ref=share"', html)
        self.assertIn(
            'href="https://x.com/intent/post?text=Tech+Digest%2C+'
            "22+de+setembro+de+2026%3A+o+que+aconteceu+de+importante"
            "+no+mundo+da+tecnologia.&amp;url=https%3A%2F%2Fdigest.joaoac.com"
            '%2Fdigest%2F2026-09-22%3Fref%3Dx"',
            html,
        )
        self.assertIn(
            'href="https://www.linkedin.com/sharing/share-offsite/?url='
            "https%3A%2F%2Fdigest.joaoac.com%2Fdigest%2F2026-09-22"
            '%3Fref%3Dlinkedin"',
            html,
        )

    def test_late_local_send_uses_next_utc_date(self):
        late = datetime(2026, 9, 22, 22, 30, tzinfo=timezone(timedelta(hours=-3)))

        html = render_html_digest(digest=_digest(), sent_at=late)

        self.assertIn("/digest/2026-09-23?ref=share", html)
        self.assertIn("23+de+setembro+de+2026", html)

    def test_uses_configured_site_url(self):
        with patch.dict(os.environ, {"DIGEST_SITE_URL": "http://localhost:3000/"}):
            html = render_html_digest(digest=_digest(), sent_at=SENT_AT)

        self.assertIn('href="http://localhost:3000/digest/2026-09-22?ref=share"', html)

    def test_empty_digest_has_no_share_block(self):
        html = render_html_digest(
            digest={"lookback_hours": 24, "articles": []},
            sent_at=SENT_AT,
        )

        self.assertNotIn("compartilhe esta edição", html)

    def test_text_lists_share_links(self):
        text = render_text_digest(digest=_digest(), sent_at=SENT_AT)

        self.assertIn(
            "compartilhe esta edição\n"
            "conhece alguém que ia gostar de saber disso? encaminhe este e-mail.\n"
            "link da edição: "
            "https://digest.joaoac.com/digest/2026-09-22?ref=share\n"
            "X: https://x.com/intent/post?text=Tech+Digest",
            text,
        )
        self.assertIn(
            "LinkedIn: https://www.linkedin.com/sharing/share-offsite/?url="
            "https%3A%2F%2Fdigest.joaoac.com%2Fdigest%2F2026-09-22"
            "%3Fref%3Dlinkedin",
            text,
        )

    def test_text_without_send_time_has_no_share_block(self):
        self.assertNotIn("compartilhe esta edição", render_text_digest(digest=_digest()))


class SendEmailTestCase(unittest.TestCase):
    def test_posts_html_and_text_to_resend(self):
        response = MagicMock()
        response.is_success = True
        response.json.return_value = {"id": "email_123"}

        with patch.dict(
            os.environ,
            {
                "RESEND_API_KEY": "re_test",
                "RESEND_TO": ("reader@example.com, other@example.com"),
            },
            clear=False,
        ):
            os.environ.pop("RESEND_FROM", None)

            with patch(
                "app.email.httpx.post",
                return_value=response,
            ) as post:
                result = send_email(
                    subject="Tech Digest — 22 de setembro de 2026",
                    html_body="<p>Hi</p>",
                    text="Hi",
                )

        self.assertEqual(result["id"], "email_123")

        args, kwargs = post.call_args

        self.assertEqual(
            args[0],
            "https://api.resend.com/emails",
        )
        self.assertEqual(
            kwargs["headers"]["Authorization"],
            "Bearer re_test",
        )
        self.assertEqual(
            kwargs["json"]["from"],
            DEFAULT_FROM,
        )
        self.assertEqual(
            kwargs["json"]["to"],
            [
                "reader@example.com",
                "other@example.com",
            ],
        )
        self.assertEqual(
            kwargs["json"]["html"],
            "<p>Hi</p>",
        )
        self.assertEqual(
            kwargs["json"]["text"],
            "Hi",
        )

    def test_missing_key_and_recipient(self):
        with (
            patch.dict(
                os.environ,
                {
                    "RESEND_API_KEY": "",
                    "RESEND_TO": "reader@example.com",
                },
                clear=False,
            ),
            self.assertRaises(RuntimeError) as missing_key,
        ):
            send_email(
                subject="S",
                html_body="<p>Hi</p>",
                text="Hi",
            )

        self.assertEqual(
            str(missing_key.exception),
            "RESEND_API_KEY is not configured",
        )

        with (
            patch.dict(
                os.environ,
                {
                    "RESEND_API_KEY": "re_test",
                    "RESEND_TO": "  ",
                },
                clear=False,
            ),
            self.assertRaises(RuntimeError) as missing_to,
        ):
            send_email(
                subject="S",
                html_body="<p>Hi</p>",
                text="Hi",
            )

        self.assertEqual(
            str(missing_to.exception),
            "RESEND_TO is not configured",
        )

    def test_api_error_raises(self):
        response = MagicMock()
        response.is_success = False
        response.status_code = 422
        response.text = "Invalid `from` field"

        with (
            patch.dict(
                os.environ,
                {
                    "RESEND_API_KEY": "re_test",
                    "RESEND_TO": "reader@example.com",
                },
                clear=False,
            ),
            patch(
                "app.email.httpx.post",
                return_value=response,
            ),
            self.assertRaises(RuntimeError) as error,
        ):
            send_email(
                subject="S",
                html_body="<p>Hi</p>",
                text="Hi",
            )

        self.assertIn("422", str(error.exception))
        self.assertIn(
            "Invalid `from` field",
            str(error.exception),
        )


class SendRetryTestCase(unittest.TestCase):
    def setUp(self):
        for patcher in (
            patch.dict(os.environ, {"RESEND_API_KEY": "re_test"}),
            patch("app.email.time.sleep", side_effect=lambda wait: self.waits.append(wait)),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.waits = []

    def _send(self, *answers, **kwargs):
        with patch("app.email.httpx.post", side_effect=answers) as post:
            try:
                result = send_email("S", "<p>Hi</p>", "Hi", to=["reader@example.com"], **kwargs)
            except RuntimeError as error:
                result = error
        return result, post

    OK = httpx.Response(200, json={"id": "email_1"})

    def test_passing_failures_are_retried_with_the_same_key(self):
        concurrent = httpx.Response(409, json={"name": "concurrent_idempotent_requests"})
        for failure in (
            httpx.ReadTimeout("slow"),
            httpx.ConnectError("down"),
            httpx.Response(503, text="unavailable"),
            httpx.Response(429, json={"name": "rate_limit_exceeded"}),
            concurrent,
        ):
            with self.subTest(failure=failure):
                result, post = self._send(failure, self.OK)
                self.assertEqual(result, {"id": "email_1"})
                keys = [call.kwargs["headers"]["Idempotency-Key"] for call in post.call_args_list]
                self.assertEqual(len(keys), 2)
                self.assertEqual(keys[0], keys[1])

    def test_different_emails_never_share_a_key(self):
        keys = {
            self._send(self.OK)[1].call_args.kwargs["headers"]["Idempotency-Key"] for _ in range(2)
        }
        self.assertEqual(len(keys), 2)

    def test_waits_what_resend_asks_up_to_a_limit(self):
        self._send(
            httpx.Response(429, headers={"retry-after": "3"}),
            httpx.Response(429, headers={"retry-after": "9999"}),
            self.OK,
        )
        self.assertEqual(self.waits, [3.0, 10.0])

    def test_final_failures_are_not_retried(self):
        for failure in (
            httpx.Response(401, text="invalid key"),
            httpx.Response(422, text="invalid to"),
            httpx.Response(429, json={"name": "daily_quota_exceeded"}),
            httpx.Response(429, json={"name": "monthly_quota_exceeded"}),
            httpx.Response(409, json={"name": "invalid_idempotent_request"}),
        ):
            with self.subTest(failure=failure):
                error, post = self._send(failure)
                self.assertIsInstance(error, EmailSendError)
                self.assertFalse(error.retryable)
                self.assertEqual(post.call_count, 1)
        self.assertEqual(self.waits, [])

    def test_gives_up_after_the_last_attempt(self):
        error, post = self._send(*[httpx.Response(500)] * 3)
        self.assertTrue(error.retryable)
        self.assertEqual(post.call_count, 3)

    def test_headers_go_in_the_message(self):
        _result, post = self._send(self.OK, headers={"X-Test": "1"}, idempotency_key="digest/a")
        self.assertEqual(post.call_args.kwargs["json"]["headers"], {"X-Test": "1"})
        self.assertEqual(post.call_args.kwargs["headers"]["Idempotency-Key"], "digest/a")

    def test_confirmation_links_are_redacted_in_logs(self):
        text = redact_text("GET https://api.example/confirm/abcdefghijklmnop failed")
        self.assertEqual(text, "GET https://api.example/confirm/[redacted] failed")


class RenderNoteTestCase(unittest.TestCase):
    def _note(self):
        return {
            "title": "Why <agents> & reviews",
            "url": "https://www.joaoac.com/blog/agents?a=1&b=2",
            "intro": "First <b>paragraph</b>.\n\nSecond & last paragraph.",
        }

    def test_missing_or_empty_note_keeps_the_current_email(self):
        kwargs = {"sent_at": SENT_AT, "unsubscribe_url": "https://api.example.com/u/1"}
        html = render_html_digest(digest=_digest(), **kwargs)
        text = render_text_digest(digest=_digest(), **kwargs)

        self.assertNotIn("uma nota do", html)
        self.assertNotIn("uma nota do", text)
        self.assertEqual(html, render_html_digest(digest={**_digest(), "note": None}, **kwargs))
        self.assertEqual(text, render_text_digest(digest={**_digest(), "note": None}, **kwargs))

    def test_html_note_comes_after_the_stories(self):
        plain = render_html_digest(digest=_digest(), sent_at=SENT_AT)
        html = render_html_digest(digest={**_digest(), "note": self._note()}, sent_at=SENT_AT)

        self.assertIn(">uma nota do joão</p>", html)
        self.assertIn("Why &lt;agents&gt; &amp; reviews</a></h2>", html)
        self.assertIn("First &lt;b&gt;paragraph&lt;/b&gt;.</p>", html)
        self.assertIn("Second &amp; last paragraph.</p>", html)
        self.assertNotIn("<b>", html)
        self.assertEqual(html.count('href="https://www.joaoac.com/blog/agents?a=1&amp;b=2"'), 2)
        self.assertIn(">ler o artigo completo&nbsp;&rarr;</a>", html)
        self.assertLess(html.index("Tom &amp; Jerry"), html.index("uma nota do joão"))
        self.assertLess(html.index("ler o artigo completo"), html.index("compartilhe esta edição"))

        # Everything else in the email is untouched: removing the block gives the plain one.
        start = html.index('<tr><td style="padding-top:32px;"><div')
        end = html.index("</td></tr>", start) + len("</td></tr>\n")
        self.assertEqual(html[:start] + html[end:], plain)

    def test_text_note_comes_after_the_stories(self):
        text = render_text_digest(
            digest={**_digest(), "note": self._note()},
            show_score=False,
            show_topics=False,
        )

        self.assertIn(
            "uma nota do joão\n"
            "Why <agents> & reviews\n"
            "\n"
            "First <b>paragraph</b>.\n"
            "\n"
            "Second & last paragraph.\n"
            "\n"
            "ler o artigo completo: https://www.joaoac.com/blog/agents?a=1&b=2",
            text,
        )
        self.assertLess(text.index("1. Tom & Jerry"), text.index("uma nota do joão"))

    def test_note_without_a_link_has_no_anchor_or_cta(self):
        note = {**self._note(), "url": ""}
        kwargs = {"sent_at": SENT_AT}

        html = render_html_digest(digest={**_digest(), "note": note}, **kwargs)
        text = render_text_digest(
            digest={**_digest(), "note": note}, show_score=False, show_topics=False
        )

        self.assertIn(">Why &lt;agents&gt; &amp; reviews</h2>", html)
        self.assertIn("Second &amp; last paragraph.", html)
        self.assertNotIn("read the post", html)
        self.assertNotIn('href=""', html)
        self.assertIn("Second & last paragraph.", text)
        self.assertNotIn("read the post", text)

        for missing in (None, "javascript:alert(1)"):
            with self.subTest(url=missing):
                html = render_html_digest(
                    digest={**_digest(), "note": {**self._note(), "url": missing}}, **kwargs
                )
                self.assertNotIn("read the post", html)
                self.assertNotIn("javascript", html)

    def test_note_is_dropped_when_there_are_no_articles(self):
        digest = {"lookback_hours": 24, "articles": [], "note": self._note()}

        self.assertNotIn("uma nota do", render_html_digest(digest=digest, sent_at=SENT_AT))
        self.assertNotIn("uma nota do", render_text_digest(digest=digest))


class SendDailyDigestTestCase(unittest.TestCase):
    def setUp(self):
        # These tests mock the database away; notes are covered in test_notes.py.
        patcher = patch("app.send_digest.get_pending_note", return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)
        patcher = patch("app.send_digest._ensure_plan")
        patcher.start()
        self.addCleanup(patcher.stop)

    def _article(self):
        return {
            "id": 7,
            "title": "Example",
            "relevance_score": 80,
            "why_interesting": "AI agents",
            "source": "Test",
            "topics": [],
            "url": "https://example.com",
            "published_at": None,
        }

    def _subscriber(self, email, token):
        return {
            "id": 1,
            "email": email,
            "unsubscribe_token": token,
        }

    def _digest(self):
        return {
            "lookback_hours": 24,
            "articles": [self._article()],
        }

    @patch("app.send_digest.mark_articles_delivered")
    @patch("app.send_digest.revalidate_published_edition")
    @patch("app.send_digest.send_email")
    @patch("app.send_digest.list_active_subscribers")
    @patch("app.send_digest.build_digest")
    def test_delivery_uses_email(
        self,
        build_digest,
        subscribers,
        send_email_mock,
        revalidate,
        mark,
    ):
        build_digest.return_value = self._digest()
        subscribers.return_value = [
            self._subscriber(
                "reader@example.com",
                "token-reader-1",
            )
        ]
        send_email_mock.return_value = {"id": "email_1"}

        with patch.dict(
            os.environ,
            {"PUBLIC_BASE_URL": "https://api.digest.joaoac.com"},
        ):
            send_daily_digest()

        send_email_mock.assert_called_once()
        kwargs = send_email_mock.call_args.kwargs
        self.assertEqual(kwargs["to"], ["reader@example.com"])
        self.assertEqual(kwargs["subject"], "Example")
        self.assertIn("Example", kwargs["html_body"])
        self.assertIn("joão coelho", kwargs["html_body"])
        self.assertIn(
            "https://api.digest.joaoac.com/unsubscribe/token-reader-1",
            kwargs["html_body"],
        )
        self.assertIn(
            "Assunto: agentes de IA",
            kwargs["text"],
        )
        self.assertIn(
            "Cancelar inscrição: https://api.digest.joaoac.com/unsubscribe/token-reader-1",
            kwargs["text"],
        )
        mark.assert_called_once()
        self.assertEqual(mark.call_args.kwargs["article_ids"], [7])
        delivered_at = mark.call_args.kwargs["delivered_at"]
        edition = (
            "https://digest.joaoac.com/digest/"
            + delivered_at.astimezone(timezone.utc).date().isoformat()
        )
        self.assertIn(edition + "?ref=share", kwargs["html_body"])
        self.assertIn(
            f"link da edição: {edition}?ref=share",
            kwargs["text"],
        )
        revalidate.assert_called_once_with()

    @patch("app.send_digest.mark_articles_delivered")
    @patch("app.send_digest.revalidate_published_edition")
    @patch("app.send_digest.send_email")
    @patch("app.send_digest.list_active_subscribers")
    @patch("app.send_digest.build_digest")
    def test_publishes_edition_after_first_successful_send(
        self,
        build_digest,
        subscribers,
        send_email_mock,
        revalidate,
        mark,
    ):
        build_digest.return_value = self._digest()
        subscribers.return_value = [
            self._subscriber("one@example.com", "token-one-aaaa"),
            self._subscriber("two@example.com", "token-two-bbbb"),
            self._subscriber("three@example.com", "token-three-cc"),
        ]
        published_before_send = []

        def send(**kwargs):
            published_before_send.append((mark.call_count, revalidate.call_count))
            if kwargs["to"] == ["one@example.com"]:
                raise RuntimeError("Resend API error (422): bad")
            return {"id": "email"}

        send_email_mock.side_effect = send

        with (
            patch.dict(
                os.environ,
                {"PUBLIC_BASE_URL": "https://api.digest.joaoac.com"},
            ),
            redirect_stdout(StringIO()),
        ):
            send_daily_digest()

        self.assertEqual(published_before_send, [(0, 0), (0, 0), (1, 1)])
        mark.assert_called_once()
        revalidate.assert_called_once_with()

    @patch("app.send_digest.mark_articles_delivered")
    @patch("app.send_digest.send_email")
    @patch("app.send_digest.list_active_subscribers")
    @patch("app.send_digest.build_digest")
    def test_failed_send_does_not_mark_delivered(
        self,
        build_digest,
        subscribers,
        send_email_mock,
        mark,
    ):
        build_digest.return_value = self._digest()
        subscribers.return_value = [self._subscriber("reader@example.com", "token-reader-1")]
        send_email_mock.side_effect = RuntimeError("Resend API error (401): invalid")

        with (
            patch.dict(
                os.environ,
                {"PUBLIC_BASE_URL": "https://api.digest.joaoac.com"},
            ),
            self.assertRaises(RuntimeError),
        ):
            send_daily_digest()

        mark.assert_not_called()

    @patch("app.send_digest.mark_articles_delivered")
    @patch("app.send_digest.send_email")
    @patch("app.send_digest.list_active_subscribers")
    @patch("app.send_digest.build_digest")
    def test_one_recipient_failure_does_not_block_others(
        self,
        build_digest,
        subscribers,
        send_email_mock,
        mark,
    ):
        build_digest.return_value = self._digest()
        subscribers.return_value = [
            self._subscriber("one@example.com", "token-one-aaaa"),
            self._subscriber("two@example.com", "token-two-bbbb"),
        ]
        send_email_mock.side_effect = [
            RuntimeError("Resend API error (422): bad one@example.com"),
            {"id": "email_2"},
        ]

        with (
            patch.dict(
                os.environ,
                {"PUBLIC_BASE_URL": "https://api.digest.joaoac.com"},
            ),
            redirect_stdout(StringIO()) as output,
        ):
            send_daily_digest()

        self.assertEqual(send_email_mock.call_count, 2)
        first = send_email_mock.call_args_list[0].kwargs
        second = send_email_mock.call_args_list[1].kwargs
        self.assertEqual(first["to"], ["one@example.com"])
        self.assertEqual(second["to"], ["two@example.com"])
        self.assertIn("token-one-aaaa", first["html_body"])
        self.assertIn("token-two-bbbb", second["html_body"])
        self.assertNotIn("two@example.com", first["html_body"])
        self.assertNotIn("one@example.com", second["html_body"])
        mark.assert_called_once()
        self.assertEqual(mark.call_args.kwargs["article_ids"], [7])
        logged = output.getvalue()
        self.assertNotIn("token-one-aaaa", logged)
        self.assertNotIn("token-two-bbbb", logged)
        self.assertNotIn("one@example.com", logged)
        self.assertIn("o***@example.com", logged)
        self.assertIn("t***@example.com", logged)

    def _send_in_rounds(self, answer):
        """Run the send with three readers; `answer(email, attempt)` plays Resend."""
        calls = []

        def send(**kwargs):
            email = kwargs["to"][0]
            calls.append(kwargs)
            return answer(email, sum(call["to"] == [email] for call in calls))

        subscribers = [
            self._subscriber(f"{name}@example.com", f"token-{name}-aaaaaaaaaaaa")
            for name in ("one", "two", "three")
        ]
        with (
            patch.dict(os.environ, {"PUBLIC_BASE_URL": "https://digest.joaoac.com"}),
            patch("app.send_digest.build_digest", return_value=self._digest()),
            patch("app.send_digest.list_active_subscribers", return_value=subscribers),
            patch("app.send_digest.mark_articles_delivered") as mark,
            patch("app.send_digest.revalidate_published_edition"),
            patch("app.send_digest.send_email", side_effect=send),
            patch("app.send_digest.time.sleep") as sleep,
            redirect_stdout(StringIO()),
        ):
            try:
                result = send_daily_digest()
            except RuntimeError as error:
                result = error
        waits = [call.args[0] for call in sleep.call_args_list]
        return result, calls, waits, mark

    def test_only_the_failed_readers_get_another_round(self):
        def answer(email, attempt):
            if email == "two@example.com" and attempt < 3:
                raise EmailSendError("Resend API error (503)", retryable=True)
            return {"id": "email"}

        result, calls, waits, mark = self._send_in_rounds(answer)

        self.assertEqual((result["sent"], result["failed_sends"]), (3, 0))
        self.assertEqual(
            [call["to"][0].split("@")[0] for call in calls],
            ["one", "two", "three", "two", "two"],
        )
        self.assertEqual(waits, list(ROUND_WAITS[:2]))
        mark.assert_called_once()

        # Same key and same content in every round, one key per reader, no address in it.
        repeated = [call for call in calls if call["to"] == ["two@example.com"]]
        self.assertTrue(all(call == repeated[0] for call in repeated))
        keys = {call["idempotency_key"] for call in calls}
        self.assertEqual(len(keys), 3)
        self.assertFalse(any("two" in key for key in keys))
        self.assertEqual(
            calls[0]["headers"]["List-Unsubscribe"],
            "<https://api.digest.joaoac.com/unsubscribe/token-one-aaaaaaaaaaaa>",
        )

    def test_a_long_outage_ends_as_a_failure(self):
        def answer(_email, _attempt):
            raise EmailSendError("Resend unreachable", retryable=True)

        result, calls, waits, mark = self._send_in_rounds(answer)

        self.assertIsInstance(result, RuntimeError)
        self.assertEqual(len(calls), 3 * (len(ROUND_WAITS) + 1))
        self.assertEqual(waits, list(ROUND_WAITS))
        mark.assert_not_called()

    @patch("app.send_digest.mark_articles_delivered")
    @patch("app.send_digest.send_email")
    @patch("app.send_digest.list_active_subscribers")
    @patch("app.send_digest.build_digest")
    def test_all_recipient_failures_do_not_mark_delivered(
        self,
        build_digest,
        subscribers,
        send_email_mock,
        mark,
    ):
        build_digest.return_value = self._digest()
        subscribers.return_value = [
            self._subscriber("one@example.com", "token-one-aaaa"),
            self._subscriber("two@example.com", "token-two-bbbb"),
        ]
        send_email_mock.side_effect = RuntimeError("Resend down")

        with (
            patch.dict(
                os.environ,
                {"PUBLIC_BASE_URL": "https://api.digest.joaoac.com"},
            ),
            self.assertRaises(RuntimeError),
        ):
            send_daily_digest()

        self.assertEqual(send_email_mock.call_count, 2)
        mark.assert_not_called()

    @patch("app.send_digest.mark_articles_delivered")
    @patch("app.send_digest.send_email")
    @patch("app.send_digest.list_active_subscribers")
    @patch("app.send_digest.build_digest")
    def test_zero_subscribers_does_not_fail(
        self,
        build_digest,
        subscribers,
        send_email_mock,
        mark,
    ):
        build_digest.return_value = self._digest()
        subscribers.return_value = []

        with redirect_stdout(StringIO()) as output:
            result = send_daily_digest()

        self.assertEqual(result["sent"], 0)
        self.assertEqual(result["subscribers"], 0)
        self.assertIn("No active subscribers", output.getvalue())
        send_email_mock.assert_not_called()
        mark.assert_not_called()

    @patch("app.send_digest.mark_articles_delivered")
    @patch("app.send_digest.send_email")
    @patch("app.send_digest.build_digest")
    def test_empty_digest_does_not_send(
        self,
        build_digest,
        send_email_mock,
        mark,
    ):
        build_digest.return_value = {
            "lookback_hours": 24,
            "articles": [],
        }

        send_daily_digest()

        send_email_mock.assert_not_called()
        mark.assert_not_called()

    def test_telegram_call_stays_commented(self):
        source = Path("app/send_digest.py").read_text()

        self.assertIn("# send_message(", source)

        for line in source.splitlines():
            self.assertFalse(line.strip().startswith("send_message("))
