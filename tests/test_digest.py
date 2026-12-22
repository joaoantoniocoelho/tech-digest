import os
import runpy
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

runpy.run_path(str(Path(__file__).with_name("_bootstrap.py")))

from app import db
from app.classifier import is_duplicate_story
from app.digest import build_digest, load_digest_config, main, select_edition


def _article(title, score=80, excerpt="", topics=None, source="Example"):
    return {
        "title": title,
        "source": source,
        "feed_excerpt": excerpt,
        "relevance_score": score,
        "topics": topics or [],
    }


class DuplicateStoryTestCase(unittest.TestCase):
    @patch("app.classifier._get_client")
    def test_jev_compares_candidate_with_selected_stories(self, get_client):
        client = get_client.return_value
        client.system_one.return_value = SimpleNamespace(
            scores={
                "duplicate": SimpleNamespace(score=2.0),
            }
        )
        selected = [_article("Introducing GPT-6 Sol and Luna")]
        candidate = _article(
            "OpenAI launches GPT-6 Sol and Luna",
            excerpt="The new models have lower prices.",
        )

        with patch.dict(os.environ, {"TYPESAFE_API_KEY": "test-key"}):
            self.assertTrue(is_duplicate_story(candidate, selected))

        call = client.system_one.call_args.kwargs
        self.assertEqual(call["state"]["candidate"]["title"], candidate["title"])
        self.assertEqual(
            call["state"]["selected_stories"][0]["title"],
            selected[0]["title"],
        )
        self.assertEqual(call["state"]["candidate"]["excerpt"], candidate["feed_excerpt"])
        self.assertEqual(call["model"], "jev-1.13.0")

    @patch("app.classifier._get_client")
    def test_related_topic_does_not_count_as_duplicate(self, get_client):
        get_client.return_value.system_one.return_value = SimpleNamespace(
            scores={"duplicate": SimpleNamespace(score=1.0)}
        )

        with patch.dict(os.environ, {"TYPESAFE_API_KEY": "test-key"}):
            self.assertFalse(
                is_duplicate_story(
                    _article("Opus 5.5 performance analysis"),
                    [_article("Claude Opus 5.5 announcement")],
                )
            )

    @patch("app.classifier._get_client")
    def test_invalid_jev_response_stops_selection(self, get_client):
        get_client.return_value.system_one.return_value = SimpleNamespace(scores={})

        with (
            patch.dict(os.environ, {"TYPESAFE_API_KEY": "test-key"}),
            self.assertRaisesRegex(ValueError, "duplicate score"),
        ):
            is_duplicate_story(
                _article("Another story"),
                [_article("A story")],
            )


LIMITS = {
    "max_ai": 2,
    "ai_hard_limit": 3,
    "max_security": 2,
    "minimum_score": 7.5,
    "max_reads": 2,
    "max_per_source": 2,
    "max_hacker_news_only": 2,
    "max_lobsters_only": 1,
    "hacker_news_hard_limit": 3,
}


def _pick(title, source=None, kind="noticia", **desk):
    return {**_article(title, source=source or title), "desk": {"kind": kind, **desk}}


class SelectEditionTestCase(unittest.TestCase):
    def _select(self, finalists, maximum=5, is_repeat=lambda candidate, chosen: False):
        return [a["title"] for a in select_edition(finalists, maximum, LIMITS, is_repeat)]

    def test_takes_the_first_ones_in_the_editors_order(self):
        self.assertEqual(self._select([_pick(t) for t in "abcdefg"]), list("abcde"))

    def test_hacker_news_never_takes_over_the_edition(self):
        finalists = [_pick(f"hn {n}", hacker_news_only=True) for n in range(8)]

        # Two at first; a third only because nothing else is left.
        self.assertEqual(self._select(finalists), ["hn 0", "hn 1", "hn 2"])
        self.assertEqual(
            self._select([*finalists, _pick("a"), _pick("b"), _pick("c")]),
            ["hn 0", "hn 1", "a", "b", "c"],
        )

    def test_ai_gives_way_to_other_subjects(self):
        finalists = [_pick(f"ai {n}", ai=True) for n in range(4)] + [_pick(t) for t in "abc"]

        self.assertEqual(self._select(finalists), ["ai 0", "ai 1", "a", "b", "c"])

    def test_an_unmissable_ai_story_goes_one_over_the_limit(self):
        finalists = [
            _pick("ai 0", ai=True),
            _pick("ai 1", ai=True),
            _pick("new model", ai=True, must=True),
            _pick("another model", ai=True, must=True),
            _pick("a"),
            _pick("b"),
        ]

        self.assertEqual(self._select(finalists), ["ai 0", "ai 1", "new model", "a", "b"])

    def test_reads_sources_and_lobsters_have_limits(self):
        finalists = [
            _pick("news"),
            *(_pick(f"read {n}", kind="leitura") for n in range(3)),
            *(_pick(f"lobsters {n}", lobsters_only=True) for n in range(2)),
            *(_pick(f"verge {n}", source="The Verge") for n in range(3)),
        ]

        self.assertEqual(
            self._select(finalists, maximum=6),
            ["news", "read 0", "read 1", "lobsters 0", "verge 0", "verge 1"],
        )

    def test_a_skipped_pick_comes_back_when_nothing_else_is_left(self):
        finalists = [_pick("ai 0", ai=True), _pick("ai 1", ai=True), _pick("ai 2", ai=True)]

        self.assertEqual(self._select([*finalists, _pick("a")]), ["ai 0", "ai 1", "ai 2", "a"])

    def test_a_good_skipped_pick_beats_a_weak_one(self):
        finalists = [
            *(_pick(f"breach {n}", kind="seguranca", score=10) for n in range(3)),
            _pick("big", score=9),
            _pick("filler", score=5),
            _pick("more filler", score=4),
        ]

        self.assertEqual(
            self._select(finalists), ["breach 0", "breach 1", "breach 2", "big", "filler"]
        )

    def test_ai_never_goes_past_its_hard_limit(self):
        finalists = [_pick(f"ai {n}", ai=True, score=10) for n in range(5)]

        self.assertEqual(
            self._select([*finalists, _pick("filler", score=4)]), ["ai 0", "ai 1", "ai 2", "filler"]
        )

    def test_news_leads_even_when_an_essay_ranks_first(self):
        finalists = [_pick("essay", kind="leitura"), _pick("news"), _pick("more")]

        self.assertEqual(self._select(finalists), ["news", "essay", "more"])
        self.assertEqual(self._select(finalists[:1]), ["essay"])

    def test_a_question_does_not_name_the_email(self):
        finalists = [_pick("Is Azure dying?"), _pick("Azure is down"), _pick("more")]

        self.assertEqual(self._select(finalists), ["Azure is down", "Is Azure dying?", "more"])
        self.assertEqual(self._select(finalists[:1]), ["Is Azure dying?"])

    def test_repeats_make_room_for_the_next(self):
        finalists = [_pick(t) for t in ("model", "model again", "other")]

        self.assertEqual(
            self._select(finalists, 2, lambda a, chosen: bool(chosen) and "again" in a["title"]),
            ["model", "other"],
        )

    def test_shipped_config_has_every_limit(self):
        self.assertEqual(set(load_digest_config()["edition"]), set(LIMITS))


class BuildDigestTestCase(unittest.TestCase):
    CONFIG = {
        "lookback_hours": 24,
        "maximum_articles": 5,
        "dedup_lookback_days": 5,
        "edition": LIMITS,
    }

    def _build(self, finalists, recent=(), duplicate=None):
        with (
            patch("app.digest.init_db"),
            patch("app.digest.load_digest_config", return_value=self.CONFIG),
            patch("app.digest.get_plan", return_value=finalists) as self.get_plan,
            patch("app.digest.get_recently_delivered", return_value=list(recent)) as self.recent,
            patch("app.digest.is_duplicate_story", side_effect=duplicate or [False] * 20) as jev,
        ):
            self.jev = jev
            with redirect_stdout(StringIO()) as self.output:
                return [a["title"] for a in build_digest("2026-12-21")["articles"]]

    def test_reads_the_plan_of_the_day(self):
        self.assertEqual(self._build([_pick("a"), _pick("b")]), ["a", "b"])
        self.get_plan.assert_called_once_with("2026-12-21")
        self.recent.assert_called_once_with(5)

    def test_story_delivered_in_the_last_days_is_skipped(self):
        titles = self._build(
            [_pick("Inkling 2 Mini is here"), _pick("Another story")],
            recent=[{"title": "Inkling 2 Mini", "feed_excerpt": ""}],
            duplicate=[True, False],
        )

        self.assertEqual(titles, ["Another story"])
        self.assertEqual(self.jev.call_args.args[1][-1]["title"], "Inkling 2 Mini")

    def test_identical_titles_are_repeats_without_asking_jev(self):
        titles = self._build([_pick("Claude Opus 5.5"), _pick("  claude  opus 5.5 ")])

        self.assertEqual(titles, ["Claude Opus 5.5"])
        self.jev.assert_not_called()

    def test_jev_offline_does_not_cost_the_edition(self):
        titles = self._build([_pick("a"), _pick("b")], duplicate=RuntimeError("down"))

        self.assertEqual(titles, ["a", "b"])
        self.assertIn("event=duplicate_check", self.output.getvalue())

    def test_no_plan_is_an_empty_edition(self):
        self.assertEqual(self._build([]), [])


class RecentlyDeliveredQueryTestCase(unittest.TestCase):
    def test_returns_only_stories_inside_the_window(self):
        now = datetime.now(timezone.utc)

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(db, "DB_PATH", Path(tmp) / "digest.db"),
        ):
            db.init_db()

            for title, days_ago in (("Two days ago", 2), ("Four days ago", 4), ("Pending", None)):
                url = f"https://example.com/{title}"
                db.save_article(
                    {
                        "source": "Example",
                        "title": title,
                        "url": url,
                        "published_at": now.isoformat(),
                        "feed_excerpt": f"Excerpt of {title}",
                    }
                )

                if days_ago is not None:
                    db.mark_articles_delivered(
                        [db.get_article_by_url(url)["id"]],
                        delivered_at=now - timedelta(days=days_ago),
                    )

            recent = db.get_recently_delivered(3)

        self.assertEqual(
            recent,
            [
                {
                    "title": "Two days ago",
                    "url": "https://example.com/Two days ago",
                    "feed_excerpt": "Excerpt of Two days ago",
                }
            ],
        )


class HtmlPreviewTestCase(unittest.TestCase):
    def test_sample_preview_writes_html_without_database(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "digest.html"

            with redirect_stdout(StringIO()):
                main(["--sample", "--html", str(path)])

            html = path.read_text(encoding="utf-8")

        self.assertIn(">tech digest</span>", html)
        self.assertIn("Formal methods with Hillel Wayne", html)
        self.assertIn("The last six months in LLMs, in five minutes", html)
        self.assertIn("What changed in SQLite this year", html)
        self.assertIn(
            "https://digest.joaoac.com/unsubscribe/preview",
            html,
        )
        self.assertNotIn("Read article", html)
        self.assertIn("destaque do dia", html)


if __name__ == "__main__":
    unittest.main()
