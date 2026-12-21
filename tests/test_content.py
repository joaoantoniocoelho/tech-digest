import runpy
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

runpy.run_path(str(Path(__file__).with_name("_bootstrap.py")))

from app.content import Page, read_page

BODY = "<article><p>" + "A paragraph long enough to be the article. " * 20 + "</p></article>"


class ReadPageTestCase(unittest.TestCase):
    def _read(self, html="", status=200):
        response = httpx.Response(
            status, text=html, request=httpx.Request("GET", "https://example.com/a")
        )

        with patch("app.content.httpx.get", return_value=response):
            return read_page("https://example.com/a")

    def test_reads_title_text_and_language(self):
        page = self._read(
            '<html lang="pt-BR"><head><title>Site name</title>'
            '<meta content="Azure &amp; Teams caem" property="og:title"></head>'
            f"<body>{BODY}</body></html>"
        )

        self.assertEqual(page.title, "Azure & Teams caem")
        self.assertEqual(page.language, "pt")
        self.assertIn("long enough", page.text or "")
        self.assertFalse(page.paywalled)

    def test_site_name_leaves_the_title(self):
        for title, expected in (
            ("Rust now runs on the moon | Example News", "Rust now runs on the moon"),
            ("Rust now runs on the moon - Example", "Rust now runs on the moon"),
            ("GPT-7 - OpenAI", "GPT-7 - OpenAI"),
        ):
            with self.subTest(title=title):
                self.assertEqual(self._read(f"<title>{title}</title>{BODY}").title, expected)

    def test_notices_a_subscriber_only_page(self):
        self.assertTrue(
            self._read(f'<script>{{"isAccessibleForFree": "False"}}</script>{BODY}').paywalled
        )

    def test_refusal_is_not_the_same_as_a_missing_page(self):
        self.assertEqual(self._read(status=403), Page(refused=True))
        self.assertEqual(self._read(status=404), Page())
        self.assertEqual(self._read("   "), Page())

        with patch("app.content.httpx.get", side_effect=httpx.ConnectError("down")):
            self.assertEqual(read_page("https://example.com/a"), Page())


if __name__ == "__main__":
    unittest.main()
