import runpy
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

runpy.run_path(str(Path(__file__).with_name("_bootstrap.py")))

from app import newsroom
from app.content import Page
from app.newsroom import choose_finalists, is_open, load_config, load_sources

NOW = datetime(2026, 12, 21, 10, tzinfo=timezone.utc)
GOOD = Page(text="word " * 200, language="en")
TITLES = (
    "Azure goes down worldwide",
    "Rust compiler gets faster",
    "Claude writes a kernel driver",
    "Passport database leaked online",
    "Firefox drops legacy extensions",
    "Quantum chip beats supercomputer",
    "Brazil changes Pix rules",
)


def _article(number, title=None):
    title = title or TITLES[number]
    return {
        "id": number,
        "source": f"Site {number}",
        "title": title,
        "url": f"https://site{number}.com/story",
        "feed_excerpt": None,
        "signals": {"techmeme_position": number},
        "seen_at": NOW - timedelta(hours=2),
    }


ARTICLES = [_article(number) for number in range(len(TITLES))]


def _answers(first, closing=None):
    """What the editor says in each pass; by default the second keeps the order."""
    keep = {"ordem": list(range(1, 20))}
    return [first, keep if closing is None else closing]


def _choices(*numbers, **values):
    return {
        "escolhas": [
            {"historia": n, "link": "a", "mesma_de": [], "tipo": "noticia", **values}
            for n in numbers
        ]
    }


class ChooseFinalistsTestCase(unittest.TestCase):
    def _choose(self, answer, articles=ARTICLES, delivered=(), pages=None, closing=None):
        pages = pages or {}
        self.opened = []

        def read(url):
            self.opened.append(url)
            return pages.get(urlsplit(url).hostname, GOOD)

        with (
            patch("app.editor.ask_json", side_effect=_answers(answer, closing)) as self.ask,
            redirect_stdout(StringIO()) as self.output,
        ):
            finalists = choose_finalists(
                articles, list(delivered), load_config(), [], NOW, read=read
            )
        self.output = self.output.getvalue()
        return [f["title"] for f in finalists]

    def test_the_editors_order_is_kept(self):
        self.assertEqual(
            self._choose(_choices(4, 1, 7, 2, 3, 6)), [TITLES[n - 1] for n in (4, 1, 7, 2, 3, 6)]
        )
        self.assertIn("editor=ok", self.output)

    def test_a_short_list_is_completed_without_repeating_anything(self):
        answer = _choices(4, 5)
        answer["escolhas"][0]["mesma_de"] = [1]

        titles = self._choose(answer)

        self.assertEqual(titles[:2], [TITLES[3], TITLES[4]])
        self.assertEqual(len(titles), 5)
        self.assertEqual(len(set(titles)), 5)
        self.assertNotIn(TITLES[0], titles)

    def test_editor_down_leaves_an_edition_by_weight(self):
        titles = self._choose(RuntimeError("HTTP 429 for reader@example.com"))

        self.assertEqual(titles, list(TITLES))
        self.assertIn("status=fallback", self.output)
        self.assertNotIn("reader@example.com", self.output)

    def test_the_second_pass_has_the_last_word(self):
        titles = self._choose(
            _choices(1, 2, 3, 4, 5), closing={"ordem": [3, 1, 5, 4], "repetidas": [2]}
        )

        self.assertEqual(titles, [TITLES[n - 1] for n in (3, 1, 5, 4)])

    def test_second_pass_down_keeps_the_first_order(self):
        titles = self._choose(_choices(5, 4, 3, 2, 1), closing=RuntimeError("down"))

        self.assertEqual(titles, [TITLES[n - 1] for n in (5, 4, 3, 2, 1)])
        self.assertIn("editor=first_pass", self.output)

    def test_pages_nobody_can_read_are_replaced(self):
        titles = self._choose(
            _choices(1, 2, 3, 4),
            pages={
                "site0.com": Page(text="x" * 5000, paywalled=True),
                "site1.com": Page(text="x" * 5000, language="ja"),
                "site2.com": Page(text="log in"),
            },
        )

        self.assertEqual(titles, [TITLES[n] for n in (3, 4, 5, 6)])
        self.assertIn("closed_pages=3", self.output)

    def test_ai_is_recognized_even_when_the_editor_forgets(self):
        with (
            patch("app.editor.ask_json", side_effect=_answers(_choices(1, 3))),
            redirect_stdout(StringIO()),
        ):
            finalists = choose_finalists(
                ARTICLES, [], load_config(), [], NOW, read=lambda url: GOOD
            )

        self.assertEqual([f["desk"]["ai"] for f in finalists[:2]], [False, True])

    def test_yesterdays_story_is_not_offered_again(self):
        told = [{"title": TITLES[0], "url": "https://elsewhere.com/x", "feed_excerpt": ""}]

        titles = self._choose(_choices(1), delivered=told)

        self.assertNotIn(TITLES[0], titles)
        self.assertIn(f"- {TITLES[0]}", self.ask.call_args_list[0].args[1])

    def test_an_empty_day_asks_nobody(self):
        self.assertEqual(self._choose(_choices(1), articles=[]), [])
        self.ask.assert_not_called()


class OpenPageTestCase(unittest.TestCase):
    def test_a_refused_page_is_trusted_only_with_evidence(self):
        config = load_config()["desk"]
        refused = Page(refused=True)
        link = {"source": "unknown.com", "signals": {}}

        self.assertFalse(is_open(refused, link, config, {}))
        self.assertTrue(is_open(refused, link, config, {"unknown.com": 0.0}))
        self.assertTrue(is_open(refused, {**link, "signals": {"hn_points": 80}}, config, {}))
        self.assertFalse(is_open(Page(), link, config, {"unknown.com": 0.0}))


class PlanEditionTestCase(unittest.TestCase):
    def test_saves_the_day_without_blocked_titles(self):
        articles = [ARTICLES[0], _article(1, "Acme (YC W26) is hiring engineers")]

        with (
            patch.object(newsroom, "get_desk_articles", return_value=articles) as desk,
            patch.object(newsroom, "get_recently_delivered", return_value=[]),
            patch.object(newsroom, "choose_finalists", return_value=["picked"]) as choose,
            patch.object(newsroom, "save_plan") as save,
        ):
            self.assertEqual(newsroom.plan_edition(NOW), ["picked"])

        self.assertEqual(choose.call_args.args[0], [ARTICLES[0]])
        self.assertEqual(desk.call_args.args[1]["Krebs on Security"], 48)
        save.assert_called_once_with("2026-12-21", ["picked"])


class ShippedSourcesTestCase(unittest.TestCase):
    def test_sources_are_valid(self):
        config = load_sources()
        names = [source["name"] for source in config["sources"]]

        self.assertEqual(set(config["signals"]), {"hacker_news", "lobsters", "techmeme"})
        self.assertEqual(len(names), len(set(names)))

        for source in config["sources"]:
            with self.subTest(source=source["name"]):
                self.assertTrue(source["url"].startswith("https://"))
                self.assertIsInstance(source.get("weight", 0), int | float)
                self.assertIsInstance(source.get("lookback_hours", 24), int)
                self.assertGreaterEqual(source.get("lookback_hours", 24), 24)


if __name__ == "__main__":
    unittest.main()
