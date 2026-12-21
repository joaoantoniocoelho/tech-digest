import json
import runpy
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

runpy.run_path(str(Path(__file__).with_name("_bootstrap.py")))

from app import db, main
from app.content import Page
from app.rss import fetch_feed

RSS_FEED = b"""<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel><title>Example feed</title>
<item><title>First</title><link>https://example.com/first</link></item>
<item><title>Second</title><link>https://example.com/second</link></item>
<item><title>Third</title><link>https://example.com/third</link></item>
</channel></rss>"""


class RSSMaxEntriesTests(unittest.TestCase):
    @patch("app.rss._download_feed", return_value=RSS_FEED)
    def test_without_max_entries_processes_all_entries(self, download):
        articles = fetch_feed("Example", "https://example.com/rss")
        self.assertEqual([article["title"] for article in articles], ["First", "Second", "Third"])
        download.assert_called_once()

    @patch("app.rss._download_feed", return_value=RSS_FEED)
    def test_with_max_entries_processes_first_entries(self, download):
        articles = fetch_feed("Example", "https://example.com/rss", max_entries=2)
        self.assertEqual([article["title"] for article in articles], ["First", "Second"])
        download.assert_called_once()

    @patch("app.rss._download_feed")
    def test_invalid_max_entries_are_rejected_before_fetch(self, download):
        for value in (0, -1, 1.5, "2", True, None):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "positive integer"):
                fetch_feed("Example", "https://example.com/rss", max_entries=value)
        download.assert_not_called()


class CollectionTests(unittest.TestCase):
    def setUp(self):
        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as temporary:
            self.db_path = Path(temporary.name)
        self.db_patcher = patch.object(db, "DB_PATH", self.db_path)
        self.db_patcher.start()
        db.init_db()

    def tearDown(self):
        self.db_patcher.stop()
        self.db_path.unlink(missing_ok=True)

    def _collect(self, *sources, config=None, collect="collect_feeds", signals=None):
        output = StringIO()

        with (
            patch.object(
                main,
                "load_sources",
                return_value={"signals": signals or {}, "sources": list(sources)},
            ),
            patch.object(
                main,
                "load_config",
                return_value={"desk": {"unreadable_domains": ["wsj.com"]}, **(config or {})},
            ),
            redirect_stdout(output),
        ):
            new = getattr(main, collect)()

        return new, output.getvalue()

    def _stored(self):
        with db.get_connection() as connection:
            return [
                (row["title"], json.loads(row["signals"] or "{}"))
                for row in connection.execute("SELECT title, signals FROM articles ORDER BY id")
            ]

    @patch("app.main.fetch_feed", return_value=[])
    def test_config_passes_optional_max_entries_to_rss(self, fetch_feed):
        self._collect({"name": "OpenAI", "url": "https://openai.com/rss.xml", "max_entries": 50})

        fetch_feed.assert_called_once_with(
            name="OpenAI", url="https://openai.com/rss.xml", max_entries=50
        )

    @patch("app.main.fetch_feed")
    def test_rss_sources_collect_and_deduplicate_urls(self, fetch_feed):
        source = {"name": "Ars Technica", "url": "https://arstechnica.com/feed"}
        addresses = ["https://example.com/a?utm_source=rss", "https://example.com/a"]
        fetch_feed.side_effect = [
            [_entry("RSS article", address), _entry("No link", "")] for address in addresses
        ]

        self.assertEqual(self._collect(source)[0], 1)
        new, output = self._collect(source)

        self.assertEqual(new, 0)
        self.assertIn("Collecting: Ars Technica", output)
        self.assertIn("Found: 2 entries", output)
        self.assertIn("New: 0", output)
        self.assertEqual(self._stored(), [("RSS article", {})])

    @patch("app.main.fetch_feed")
    def test_blocked_titles_are_not_saved(self, fetch_feed):
        fetch_feed.return_value = [
            _entry(title, f"https://example.com/{index}")
            for index, title in enumerate(
                ["Tasklet (YC P26) Is Hiring Engineers", "Hiring is broken", "Switcher (2004)"]
            )
        ]

        new, _ = self._collect(
            {"name": "Example", "url": "https://example.com/rss"},
            config={
                "title_filters": {"blocked_phrases": ["is hiring"], "block_dated_titles": True}
            },
        )

        self.assertEqual(new, 1)
        self.assertEqual([title for title, _ in self._stored()], ["Hiring is broken"])

    @patch("app.main.read_page")
    @patch("app.main.read_techmeme")
    @patch("app.main.read_lobsters", side_effect=RuntimeError("down"))
    @patch("app.main.read_hacker_news")
    def test_one_place_down_does_not_cost_the_others(self, hacker_news, lobsters, techmeme, page):
        hacker_news.return_value = [_entry("Azure is down", "https://a.com/1", hn_points=90)]
        techmeme.return_value = [
            _entry("Azure goes dark", "https://a.com/1", techmeme_position=0),
            _entry("Techmeme's words", "https://b.com/2", techmeme_position=1, borrowed_title=1),
            _entry("Paid story", "https://wsj.com/3", techmeme_position=2, borrowed_title=1),
        ]
        page.return_value = Page(title="The page's own words")

        new, output = self._collect(
            collect="collect_signals",
            signals={"hacker_news": True, "lobsters": True, "techmeme": "https://techmeme.com"},
        )

        self.assertEqual(new, 3)
        self.assertIn("place=lobsters status=error", output)
        self.assertEqual(
            self._stored(),
            [
                ("Azure is down", {"hn_points": 90, "techmeme_position": 0}),
                ("The page's own words", {"techmeme_position": 1}),
                ("Paid story", {"techmeme_position": 2, "borrowed_title": 1}),
            ],
        )
        page.assert_called_once_with("https://b.com/2")

    @patch("app.main.read_page", return_value=Page(refused=True))
    def test_a_page_without_a_title_keeps_the_borrowed_one(self, page):
        article = _entry("Techmeme's words", "https://b.com/2", borrowed_title=1)

        self.assertIs(main.with_own_title(article, []), article)

    @patch("app.main.read_hacker_news")
    def test_places_turned_off_are_not_read(self, hacker_news):
        self.assertEqual(self._collect(collect="collect_signals")[0], 0)
        hacker_news.assert_not_called()


def _entry(title, url, **signals):
    return {
        "source": "Example",
        "title": title,
        "url": url,
        "published_at": None,
        "feed_excerpt": None,
        **({"signals": signals} if signals else {}),
    }


if __name__ == "__main__":
    unittest.main()
