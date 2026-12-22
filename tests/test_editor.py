import runpy
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

runpy.run_path(str(Path(__file__).with_name("_bootstrap.py")))

from app.editor import MAX_LINKS, OPENING_LENGTH, close, describe, link_order, rank

NOW = datetime(2026, 12, 21, 10, tzinfo=timezone.utc)


def _link(title, url, source="site", **signals):
    return {
        "title": title,
        "url": url,
        "source": source,
        "feed_excerpt": None,
        "signals": signals,
    }


def _story(*links, weight=5.0):
    return {
        "weight": weight,
        "articles": list(links),
        "links": list(links),
        "seen_at": NOW - timedelta(hours=3),
    }


STORIES = [
    _story(
        _link("Azure is down", "https://a.com/1", hn_points=700, hn_comments=300),
        _link("Azure outage hits Teams", "https://b.com/1", techmeme_position=0),
    ),
    _story(_link("Go 1.28 released", "https://go.dev/1", source="Go Blog")),
    _story(_link("Azure recovers", "https://c.com/1")),
]


def _choice(number, **values):
    return {"historia": number, "link": "a", "mesma_de": [], "tipo": "noticia", **values}


class EditorTestCase(unittest.TestCase):
    def _rank(self, *choices, delivered=()):
        with patch("app.editor.ask_json", return_value={"escolhas": list(choices)}) as self.ask:
            return rank(STORIES, {"Go Blog": 1.0}, list(delivered), NOW)

    def test_reads_the_answer(self):
        first, second = self._rank(
            _choice(2, tipo="lancamento"),
            _choice(1, link="b", mesma_de=[3], ia=True, obrigatoria=True, motivo="caiu tudo"),
        )

        self.assertEqual((first["number"], first["kind"], first["ai"]), (2, "lancamento", False))
        self.assertEqual([a["title"] for a in second["links"]][0], "Azure outage hits Teams")
        self.assertEqual(len(second["links"]), 2)
        self.assertTrue(second["ai"] and second["must"])
        self.assertEqual((second["same_as"], second["reason"]), ([3], "caiu tudo"))

    def test_a_bare_product_name_gives_way_to_a_title_that_tells_the_news(self):
        official = _link("Gemini Helium", "https://google.com/1", source="Google")
        story = _story(
            official,
            _link("Is Gemini Helium any good at all?", "https://a.com/1", source="Go Blog"),
            _link("Some blog repeats the Helium news", "https://b.com/1", source="unknown"),
            _link("Google launches a faster Gemini Helium", "https://c.com/1", source="Go Blog"),
        )

        with patch("app.editor.ask_json", return_value={"escolhas": [_choice(1)]}):
            told = rank([story], {"Google": 1.0, "Go Blog": 1.0}, [], NOW)
            alone = rank([_story(official)], {"Google": 1.0}, [], NOW)

        telling = _choice(1, link="b")
        story = _story(
            official,
            _link("Google unveils its fastest Gemini", "https://closed.com/1", source="Go Blog"),
            _link("Google launches a faster Gemini Helium", "https://c.com/1", source="Go Blog"),
        )

        with patch("app.editor.ask_json", return_value={"escolhas": [telling]}):
            closed = rank([story], {"Google": 1.0, "Go Blog": 1.0}, [], NOW)

        self.assertEqual(told[0]["links"][0]["url"], "https://c.com/1")
        self.assertIn(official["url"], [link["url"] for link in told[0]["links"]])
        self.assertEqual(alone[0]["links"][0]["url"], official["url"])
        # When the chosen page does not open, the bare name is still the last resort.
        self.assertEqual(
            [link["url"] for link in closed[0]["links"]],
            ["https://closed.com/1", "https://c.com/1", official["url"]],
        )

    def test_a_story_is_picked_once(self):
        picks = self._rank(_choice(1, mesma_de=[3]), _choice(3), _choice(1), _choice(2))

        self.assertEqual([p["number"] for p in picks], [1, 2])

    def test_nonsense_in_the_answer_is_skipped(self):
        picks = self._rank(
            "text",
            _choice(99),
            _choice(0),
            _choice(True),
            _choice("1"),
            _choice(2, link="z", mesma_de="x", tipo="poema", ia="sim"),
        )

        self.assertEqual([p["number"] for p in picks], [2])
        self.assertEqual((picks[0]["kind"], picks[0]["ai"]), ("noticia", False))
        self.assertEqual(picks[0]["links"][0]["title"], "Go 1.28 released")

    def test_an_answer_with_nothing_usable_is_an_error(self):
        with self.assertRaisesRegex(ValueError, "picked nothing"):
            self._rank(_choice(99))

    def test_the_editor_sees_signals_and_what_already_went_out(self):
        self._rank(_choice(1), delivered=["Yesterday's news"])

        data = self.ask.call_args.args[1]
        self.assertIn("- Yesterday's news", data)
        self.assertIn("700 votos e 300 comentários no Hacker News, 1º na capa do Techmeme", data)
        self.assertIn("2 sites; há 3h", data)
        self.assertIn("sem votos", data)

    def test_excerpt_and_long_titles_are_cut(self):
        story = _story({**_link("t" * 500, "https://a.com/1"), "feed_excerpt": "e " * 500})
        text = describe([{**story, "options": story["links"]}], NOW)

        self.assertLess(len(text), 500)

    def test_known_sources_and_voted_pages_come_first_one_per_site(self):
        links = [
            _link("x", "https://x.com/1"),
            _link("voted", "https://v.com/1", hn_points=90),
            _link("own", "https://own.com/1", source="Own"),
            _link("own again", "https://own.com/2", source="Own"),
            *(_link(f"s{n}", f"https://s{n}.com/") for n in range(5)),
        ]

        ordered = link_order(links, {"Own": 0.0})

        self.assertEqual([link["title"] for link in ordered][:3], ["own", "voted", "x"])
        self.assertEqual(len(ordered), MAX_LINKS)


class ClosingTestCase(unittest.TestCase):
    FINALISTS = [
        {**_link(title, f"https://{title}.com/"), "text": "t" * 5000, "desk": {"weight": 5.0}}
        for title in ("one", "two", "three", "four")
    ]

    def _close(self, **answer):
        with patch("app.editor.ask_json", return_value=answer) as self.ask:
            return [(f["title"], f["desk"]["grade"]) for f in close(self.FINALISTS)]

    def test_new_order_drops_repeats_and_keeps_what_was_forgotten(self):
        closed = self._close(
            notas=[{"numero": 3, "nota": 9}, {"numero": 1, "nota": 6}, "noise"],
            ordem=[3, 1, 3, 99, "2"],
            repetidas=[4],
        )

        self.assertEqual(closed, [("three", 9), ("one", 6), ("two", None)])

    def test_the_size_of_a_story_weighs_next_to_the_grade(self):
        finalists = [
            {**self.FINALISTS[n], "desk": {"weight": weight}}
            for n, weight in enumerate((5.0, 15.0, 5.0))
        ]
        grades = [{"numero": 1, "nota": 8}, {"numero": 2, "nota": 7}, {"numero": 3, "nota": "x"}]

        with patch("app.editor.ask_json", return_value={"notas": grades, "ordem": [1, 2, 3]}):
            closed = close(finalists)

        self.assertEqual([f["title"] for f in closed], ["two", "one", "three"])
        self.assertEqual([f["desk"]["score"] for f in closed], [11.5, 9.5, 6.5])

    def test_reads_only_the_opening_of_each_page(self):
        self._close(ordem=[1])

        self.assertLess(len(self.ask.call_args.args[1]), 4 * (OPENING_LENGTH + 100))

    def test_an_empty_edition_is_an_error(self):
        for answer in ({"ordem": []}, {"ordem": [1, 2], "repetidas": [1, 2]}, {"ordem": "x"}):
            with self.subTest(answer=answer), self.assertRaisesRegex(ValueError, "empty"):
                self._close(**answer)


if __name__ == "__main__":
    unittest.main()
