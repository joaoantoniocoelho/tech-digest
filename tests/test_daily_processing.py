import ast
import json
import runpy
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
from unittest.mock import patch

runpy.run_path(str(Path(__file__).with_name("_bootstrap.py")))

import yaml

from app import db
from app.db import (
    get_desk_articles,
    get_plan,
    init_db,
    record_processing_error,
    save_classification,
    save_plan,
)
from app.process_daily import process_daily
from app.processor import (
    MAX_PROCESSING_ATTEMPTS,
    _get_fallback_content,
    _prepare_classification_content,
    process_articles,
)
from app.scoring import calculate_relevance_score


def _hours_ago(hours: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()


class DailyProcessingTestCase(unittest.TestCase):
    def setUp(self):
        with tempfile.NamedTemporaryFile(
            suffix=".db",
            delete=False,
        ) as tmp:
            self.db_path = Path(tmp.name)
        self.db_patcher = patch.object(
            db,
            "DB_PATH",
            self.db_path,
        )
        self.db_patcher.start()
        init_db()
        self._url_counter = 0

    def tearDown(self):
        self.db_patcher.stop()
        self.db_path.unlink(missing_ok=True)

    def _insert(
        self,
        *,
        source="Test Source",
        title="Test Title",
        published_at=None,
        discovered_at=None,
        processed_at=None,
        failed_at=None,
        processing_attempts=0,
        feed_excerpt=None,
        relevance_score=None,
        delivered_at=None,
        signals=None,
    ):
        self._url_counter += 1
        url = f"https://example.com/article-{self._url_counter}"

        if discovered_at is None:
            discovered_at = datetime.now(timezone.utc).isoformat()

        with db.get_connection() as connection:
            connection.execute(
                """
                INSERT INTO articles (
                    source,
                    title,
                    url,
                    published_at,
                    discovered_at,
                    processed_at,
                    failed_at,
                    processing_attempts,
                    feed_excerpt,
                    relevance_score,
                    delivered_at,
                    signals
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source,
                    title,
                    url,
                    published_at,
                    discovered_at,
                    processed_at,
                    failed_at,
                    processing_attempts,
                    feed_excerpt,
                    relevance_score,
                    delivered_at,
                    json.dumps(signals) if signals else None,
                ),
            )

            row = connection.execute(
                "SELECT id FROM articles WHERE url = ?",
                (url,),
            ).fetchone()

        return {
            "id": row["id"],
            "source": source,
            "title": title,
            "url": url,
        }

    def test_recent_article_is_eligible(self):
        article = self._insert(
            published_at=_hours_ago(2),
        )

        eligible = get_desk_articles(
            lookback_hours=24,
        )

        self.assertEqual(
            [item["id"] for item in eligible],
            [article["id"]],
        )

    def test_old_article_is_not_eligible(self):
        self._insert(
            title="Old imported article",
            published_at=_hours_ago(48),
            discovered_at=_hours_ago(1),
        )

        eligible = get_desk_articles(
            lookback_hours=24,
        )

        self.assertEqual(eligible, [])

    def test_uses_discovered_at_when_published_at_missing(self):
        recent = self._insert(
            title="No publication date",
            published_at=None,
            discovered_at=_hours_ago(3),
        )
        self._insert(
            title="Old discovery",
            published_at=None,
            discovered_at=_hours_ago(48),
        )

        eligible = get_desk_articles(
            lookback_hours=24,
        )

        self.assertEqual(
            [item["id"] for item in eligible],
            [recent["id"]],
        )

    def test_prefers_published_at_over_recent_discovery(self):
        self._insert(
            title="Historical RSS entry",
            published_at=_hours_ago(72),
            discovered_at=_hours_ago(1),
        )

        eligible = get_desk_articles(
            lookback_hours=28,
        )

        self.assertEqual(eligible, [])

    def test_processes_all_eligible_articles_without_batch_limit(self):
        inserted = [
            self._insert(
                source=f"Source {index % 5}",
                title=f"Article {index}",
                published_at=_hours_ago(1),
            )
            for index in range(25)
        ]

        eligible = get_desk_articles(
            lookback_hours=24,
        )

        self.assertEqual(len(eligible), 25)
        self.assertEqual(
            {item["id"] for item in eligible},
            {item["id"] for item in inserted},
        )

    def test_votes_keep_an_older_link_on_the_desk(self):
        voted = self._insert(title="Growing", published_at=_hours_ago(60), signals={"hn_points": 9})
        self._insert(title="Too old", published_at=_hours_ago(120), signals={"hn_points": 900})

        eligible = get_desk_articles(lookback_hours=24)

        self.assertEqual([item["id"] for item in eligible], [voted["id"]])
        self.assertEqual(eligible[0]["signals"], {"hn_points": 9})

    def test_failed_and_delivered_articles_are_excluded(self):
        self._insert(published_at=_hours_ago(2), delivered_at=_hours_ago(1))
        self._insert(published_at=_hours_ago(2), failed_at=_hours_ago(1), processing_attempts=3)

        self.assertEqual(get_desk_articles(lookback_hours=24), [])

    def test_a_classified_article_that_did_not_go_out_may_still_go(self):
        article = self._insert(
            published_at=_hours_ago(2), processed_at=_hours_ago(1), relevance_score=20
        )

        eligible = get_desk_articles(lookback_hours=24)

        self.assertEqual([item["id"] for item in eligible], [article["id"]])

    def test_slow_source_stays_eligible_for_its_own_window(self):
        blog = self._insert(source="Julia Evans", title="Blog post", published_at=_hours_ago(60))
        self._insert(source="Hacker News", title="Old HN item", published_at=_hours_ago(60))
        self._insert(source="Julia Evans", title="Older post", published_at=_hours_ago(90))

        eligible = get_desk_articles(
            lookback_hours=28,
            source_lookback_hours={"Julia Evans": 76},
        )

        self.assertEqual([item["id"] for item in eligible], [blog["id"]])

    def _pick(self, article, kind="noticia"):
        return {**article, "desk": {"kind": kind}}

    def test_plan_keeps_the_editors_order_for_its_day_only(self):
        first, second = self._insert(title="First"), self._insert(title="Second")

        save_plan("2026-12-21", [self._pick(second), self._pick(first, "leitura")])

        self.assertEqual([a["id"] for a in get_plan("2026-12-21")], [second["id"], first["id"]])
        self.assertEqual(get_plan("2026-12-21")[1]["desk"]["kind"], "leitura")
        self.assertEqual(get_plan("2026-12-22"), [])

    def test_a_new_plan_replaces_the_old_one(self):
        first, second = self._insert(title="First"), self._insert(title="Second")

        save_plan("2026-12-21", [self._pick(first)])
        save_plan("2026-12-21", [self._pick(second)])

        self.assertEqual([a["id"] for a in get_plan("2026-12-21")], [second["id"]])

    def test_delivered_articles_leave_the_plan_and_keep_the_sent_order(self):
        first, second = self._insert(title="First"), self._insert(title="Second")
        save_plan("2026-12-21", [self._pick(first), self._pick(second)])

        db.mark_articles_delivered([second["id"], first["id"]])
        save_plan("2026-12-22", [])

        self.assertEqual(get_plan("2026-12-21"), [])
        edition = db.get_latest_edition()
        self.assertEqual([a["title"] for a in edition["articles"]], ["Second", "First"])


class ProcessorSafeguardTestCase(unittest.TestCase):
    def setUp(self):
        with tempfile.NamedTemporaryFile(
            suffix=".db",
            delete=False,
        ) as tmp:
            self.db_path = Path(tmp.name)
        self.db_patcher = patch.object(
            db,
            "DB_PATH",
            self.db_path,
        )
        self.db_patcher.start()
        init_db()

        with db.get_connection() as connection:
            connection.execute(
                """
                INSERT INTO articles (
                    source,
                    title,
                    url,
                    published_at
                )
                VALUES (?, ?, ?, ?)
                """,
                (
                    "Test Source",
                    "Test Title",
                    "https://example.com/article",
                    _hours_ago(2),
                ),
            )
            self.article_id = connection.execute(
                "SELECT id FROM articles WHERE url = ?",
                ("https://example.com/article",),
            ).fetchone()["id"]

        self.article = {
            "id": self.article_id,
            "source": "Test Source",
            "title": "Test Title",
            "url": "https://example.com/article",
            "feed_excerpt": None,
            "text": None,
        }

    def tearDown(self):
        self.db_patcher.stop()
        self.db_path.unlink(missing_ok=True)

    def _load_zero_features(self):
        with open("config/interests.yaml") as file:
            profile = yaml.safe_load(file)

        return {feature_id: 0 for feature_id in profile["features"]}

    def _row(self):
        with db.get_connection() as connection:
            return connection.execute(
                "SELECT * FROM articles WHERE id = ?",
                (self.article_id,),
            ).fetchone()

    def test_truncates_long_content_head_and_tail(self):
        content = "a" * 30000
        prepared = _prepare_classification_content(content)

        self.assertLess(len(prepared), len(content))
        self.assertTrue(prepared.startswith("a" * 20000))
        self.assertTrue(prepared.endswith("a" * 5000))
        self.assertIn(
            "[... article content omitted ...]",
            prepared,
        )

    def test_rss_excerpt_length_boundary(self):
        for length, accepted in ((8, False), (99, False), (100, True)):
            with self.subTest(length=length):
                self.article["feed_excerpt"] = "x" * length
                expected = "x" * length if accepted else None
                self.assertEqual(_get_fallback_content(self.article), expected)

    @patch("app.processor.classify_article")
    def test_page_text_is_what_gets_classified(
        self,
        classify_article,
    ):
        self.article["text"] = "x" * 300
        self.article["feed_excerpt"] = "RSS summary " * 12
        classify_article.return_value = {
            "feature_strengths": self._load_zero_features(),
            "importance": 1,
            "why_interesting": "Useful background.",
            "topics": ["Testing"],
        }

        summary = process_articles([self.article])

        self.assertEqual(summary["processed"], 1)
        self.assertEqual(summary["failed"], 0)
        self.assertIsNotNone(self._row()["processed_at"])

        classify_article.assert_called_once()
        self.assertEqual(
            classify_article.call_args.kwargs["content"],
            "x" * 300,
        )
        self.assertEqual(
            classify_article.call_args.kwargs["title"],
            self.article["title"],
        )

    @patch("app.processor.classify_article")
    def test_rss_excerpt_is_used_without_page_text(
        self,
        classify_article,
    ):
        excerpt = (
            "Meet GPT-6 Sol and Luna, two models that bring frontier "
            "intelligence to everyday work with different balances of "
            "capability and cost."
        )
        self.assertEqual(len(excerpt), 133)
        self.article["feed_excerpt"] = excerpt
        self.article["text"] = None
        classify_article.return_value = {
            "feature_strengths": self._load_zero_features(),
            "importance": 1,
            "why_interesting": "Excerpt was enough.",
            "topics": ["RSS"],
        }

        summary = process_articles([self.article])

        self.assertEqual(summary["processed"], 1)
        self.assertEqual(summary["failed"], 0)
        classify_article.assert_called_once()
        self.assertEqual(
            classify_article.call_args.kwargs["content"],
            excerpt,
        )
        self.assertNotIn(
            "Full article content is unavailable",
            classify_article.call_args.kwargs["content"],
        )
        row_values = [str(value) for value in self._row() if value is not None]
        self.assertNotIn(excerpt, row_values)

    @patch("app.processor.classify_article")
    def test_100_character_excerpt_is_used_without_page_text(
        self,
        classify_article,
    ):
        excerpt = "x" * 100
        self.article["feed_excerpt"] = excerpt
        classify_article.return_value = {
            "feature_strengths": self._load_zero_features(),
            "importance": 1,
            "why_interesting": "Useful summary.",
            "topics": ["RSS"],
        }

        summary = process_articles([self.article])

        self.assertEqual(summary, {"processed": 1, "failed": 0})
        self.assertEqual(classify_article.call_args.kwargs["content"], excerpt)

    @patch("app.processor.classify_article")
    def test_nothing_to_read_uses_metadata_only_classification(
        self,
        classify_article,
    ):
        self.article["text"] = None
        self.article["feed_excerpt"] = "too short"
        feature_strengths = self._load_zero_features()
        classify_article.return_value = {
            "feature_strengths": feature_strengths,
            "importance": 2,
            "why_interesting": "Title suggests a major model release.",
            "topics": ["Models"],
        }

        with open("config/interests.yaml") as file:
            profile = yaml.safe_load(file)

        expected_score = calculate_relevance_score(
            feature_strengths=feature_strengths,
            profile=profile,
            importance=2,
        )

        output = StringIO()
        with redirect_stdout(output):
            summary = process_articles([self.article])

        self.assertEqual(summary["processed"], 1)
        self.assertEqual(summary["failed"], 0)
        self.assertIn(
            "No article text or RSS excerpt; using title/URL metadata only",
            output.getvalue(),
        )

        classify_article.assert_called_once()
        content = classify_article.call_args.kwargs["content"]
        self.assertEqual(
            classify_article.call_args.kwargs["title"],
            self.article["title"],
        )
        self.assertIn(self.article["url"], content)
        self.assertIn(
            "Full article content is unavailable",
            content,
        )
        self.assertIn(
            "Only the title and URL may be used as evidence",
            content,
        )
        self.assertIn(
            "Classification must be conservative",
            content,
        )
        self.assertIn(
            "Do not infer unsupported details",
            content,
        )
        self.assertNotIn(self.article["title"], content)

        row = self._row()
        self.assertEqual(
            row["relevance_score"],
            expected_score,
        )
        self.assertEqual(
            row["why_interesting"],
            "Title suggests a major model release.",
        )
        self.assertIn("Models", row["topics"])
        self.assertIsNotNone(row["processed_at"])
        self.assertIsNone(row["last_processing_error"])
        self.assertIsNone(row["failed_at"])
        self.assertEqual(row["processing_attempts"], 0)

        stored_values = [str(value) for value in dict(row).values() if value is not None]
        self.assertTrue(
            all("Full article content is unavailable" not in value for value in stored_values)
        )
        self.assertTrue(
            all("Do not infer unsupported details" not in value for value in stored_values)
        )

    @patch("app.processor.classify_article")
    def test_marks_failed_after_max_classification_attempts(
        self,
        classify_article,
    ):
        self.article["text"] = "x" * 300
        classify_article.side_effect = RuntimeError("TypeSafe down")

        for _ in range(MAX_PROCESSING_ATTEMPTS):
            process_articles([self.article])

        row = self._row()
        self.assertEqual(
            row["processing_attempts"],
            MAX_PROCESSING_ATTEMPTS,
        )
        self.assertIsNotNone(row["failed_at"])

        eligible = get_desk_articles(
            lookback_hours=24,
        )
        self.assertEqual(eligible, [])

    def test_save_classification_clears_previous_error(self):
        record_processing_error(
            article_id=self.article_id,
            error="temporary failure",
            fail_after_attempts=MAX_PROCESSING_ATTEMPTS,
        )

        save_classification(
            article_id=self.article_id,
            result={
                "relevance_score": 70,
                "why_interesting": "Cleared.",
                "topics": ["Retry"],
            },
        )

        row = self._row()
        self.assertIsNotNone(row["processed_at"])
        self.assertIsNone(row["failed_at"])
        self.assertIsNone(row["last_processing_error"])

    @patch("app.processor.classify_article")
    def test_classifier_exception_increments_attempts(
        self,
        classify_article,
    ):
        self.article["text"] = "x" * 300
        classify_article.side_effect = RuntimeError("TypeSafe down")

        summary = process_articles([self.article])

        self.assertEqual(summary["processed"], 0)
        self.assertEqual(summary["failed"], 1)

        row = self._row()
        self.assertEqual(row["processing_attempts"], 1)
        self.assertIsNone(row["failed_at"])
        self.assertIsNone(row["processed_at"])
        self.assertIn(
            "TypeSafe down",
            row["last_processing_error"],
        )

    @patch("app.processor.classify_article")
    def test_save_classification_does_not_persist_content(
        self,
        classify_article,
    ):
        self.article["text"] = "secret article body " * 20
        classify_article.return_value = {
            "feature_strengths": self._load_zero_features(),
            "importance": 1,
            "why_interesting": "AI agents",
            "topics": ["AI agents"],
        }

        process_articles([self.article])

        row = self._row()
        values = [str(value) for value in dict(row).values() if value is not None]

        self.assertTrue(all("secret article body" not in value for value in values))

        with db.get_connection() as connection:
            columns = {info["name"] for info in connection.execute("PRAGMA table_info(articles)")}

        self.assertEqual(row["importance"], 1)
        self.assertEqual(json.loads(row["feature_strengths"]), self._load_zero_features())

        self.assertNotIn("content", columns)
        self.assertNotIn("probabilities", columns)
        self.assertNotIn("confidence", columns)
        self.assertNotIn("raw_jev", columns)


class ProcessDailyTestCase(unittest.TestCase):
    def test_labels_only_the_planned_articles_still_without_a_label(self):
        plan = [
            {"id": 1, "processed_at": None},
            {"id": 2, "processed_at": "2026-12-20 10:00:00"},
            {"id": 3, "processed_at": None},
        ]
        chosen = [{"id": 1, "text": "page one"}, {"id": 2, "text": "page two"}]

        with (
            patch("app.process_daily.init_db"),
            patch("app.process_daily.plan_edition", return_value=chosen),
            patch("app.process_daily.get_plan", return_value=plan),
            patch(
                "app.process_daily.process_articles", return_value={"processed": 2, "failed": 0}
            ) as label,
            redirect_stdout(StringIO()),
        ):
            summary = process_daily()

        self.assertEqual(
            [(a["id"], a["text"]) for a in label.call_args.args[0]], [(1, "page one"), (3, None)]
        )
        self.assertEqual(summary["eligible"], 2)


class CollectionEntryPointTestCase(unittest.TestCase):
    def test_main_does_not_import_processor(self):
        source = Path("app/main.py").read_text()
        tree = ast.parse(source)
        imported_names = set()

        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    imported_names.add(alias.name)

        self.assertNotIn("process_articles", imported_names)
        self.assertNotIn("process_daily", imported_names)
        self.assertNotIn("classify_article", imported_names)

    def test_processor_has_no_batch_size(self):
        source = Path("app/processor.py").read_text()
        self.assertNotIn("PROCESSING_BATCH_SIZE", source)
        self.assertNotIn("Batch distribution", source)

    def test_db_has_no_round_robin_selection(self):
        source = Path("app/db.py").read_text()
        self.assertNotIn("ROW_NUMBER()", source)
        self.assertNotIn("PARTITION BY source", source)


if __name__ == "__main__":
    unittest.main()
