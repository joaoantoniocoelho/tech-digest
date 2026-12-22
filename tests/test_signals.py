import runpy
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import httpx

runpy.run_path(str(Path(__file__).with_name("_bootstrap.py")))

from app import db, signals
from app.signals import merge_signals, parse_techmeme, read_hacker_news, read_lobsters

SITES = {"arstechnica.com": "Ars Technica"}

# The shape of Techmeme's front page: a paid lead with readable coverage, then an open lead.
TECHMEME = """
<DIV ID="topcol1"><DIV CLASS="item"><CITE><A HREF="x">Ann Lee</A> / <A HREF="x">WSJ</A>:</CITE>
<SPAN pml="261221p1"></SPAN>
<STRONG CLASS="L1"><A CLASS="ourh" HREF="https://www.wsj.com/a?mod=1&amp;utm_source=t">Meta
 is <I>down</I> &amp; out</A></STRONG> &mdash; Half the world noticed </DIV>
<DIV CLASS="di"><CITE><A HREF="x">Ars Technica</A>:</CITE>&nbsp;
<A HREF="https://arstechnica.com/b">Meta outage explained</A></DIV>
<DIV CLASS="di"><CITE><A HREF="x">Joe / Paid News</A>:</CITE>&nbsp;
<A HREF="https://bloomberg.com/c">Behind a wall</A></DIV>
<SPAN>More:</SPAN>&nbsp;<span class="bls"><A HREF="1">a</A>, <A HREF="2">b</A></span>
<DIV CLASS="last item"><CITE>Example:</CITE><SPAN pml="261221p2"></SPAN>
<A CLASS="ourh" HREF="https://example.com/d">Second story</A></DIV>
"""


def _response(status=200, **content):
    return httpx.Response(status, request=httpx.Request("GET", "https://example.com"), **content)


class ReadersTestCase(unittest.TestCase):
    def test_hacker_news_keeps_votes_and_the_real_site(self):
        hits = [
            {
                "title": "Azure is down",
                "url": "https://arstechnica.com/azure?utm_source=hn",
                "created_at": "2026-12-21T01:00:00Z",
                "points": 700,
                "num_comments": 300,
            },
            {"title": "Ask HN: anything?", "url": None, "created_at": "x", "points": 90},
        ]

        with patch("app.signals.httpx.get", return_value=_response(json={"hits": hits})) as get:
            articles = read_hacker_news(SITES, datetime(2026, 12, 21, tzinfo=timezone.utc))

        self.assertEqual(len(articles), 1)
        self.assertEqual(articles[0]["source"], "Ars Technica")
        self.assertEqual(articles[0]["url"], "https://arstechnica.com/azure")
        self.assertEqual(articles[0]["signals"], {"hn_points": 700, "hn_comments": 300})
        self.assertIn("points>=40", get.call_args.kwargs["params"]["numericFilters"])

    def test_lobsters_skips_posts_without_a_page(self):
        stories = [
            {"title": "A", "url": "https://a.com/1", "created_at": "2026-12-21", "score": 30},
            {"title": "Text post", "url": "", "created_at": "2026-12-21", "score": 9},
        ]

        with patch("app.signals.httpx.get", return_value=_response(json=stories)):
            articles = read_lobsters({})

        self.assertEqual([a["signals"] for a in articles], [{"lobsters_score": 30}])

    @patch("app.signals.time.sleep")
    def test_a_refused_request_is_tried_again(self, sleep):
        answers = [_response(503), _response(json=[])]

        with patch("app.signals.httpx.get", side_effect=answers):
            self.assertEqual(read_lobsters({}), [])

        with (
            patch("app.signals.httpx.get", return_value=_response(503)) as get,
            self.assertRaises(httpx.HTTPStatusError),
        ):
            read_lobsters({})
        self.assertEqual(get.call_count, 1 + len(signals.RETRY_WAITS_SECONDS))

    def test_techmeme_ties_readable_coverage_to_its_lead(self):
        lead, coverage, second = parse_techmeme(TECHMEME, ["wsj.com", "bloomberg.com"], SITES)

        self.assertEqual(lead["title"], "Meta is down & out")
        self.assertEqual(lead["source"], "WSJ")
        self.assertEqual(lead["url"], "https://www.wsj.com/a?mod=1")
        self.assertEqual(lead["feed_excerpt"], "Half the world noticed")
        self.assertEqual(
            lead["signals"],
            {
                "techmeme_id": "261221p1",
                "techmeme_position": 0,
                "techmeme_coverage": 2,
                "borrowed_title": 1,
            },
        )
        self.assertEqual(coverage["title"], "Meta outage explained")
        self.assertEqual(coverage["source"], "Ars Technica")
        self.assertEqual(coverage["signals"]["techmeme_id"], "261221p1")
        self.assertNotIn("borrowed_title", coverage["signals"])
        self.assertEqual(second["signals"]["techmeme_position"], 1)

    def test_techmeme_with_another_layout_is_empty(self):
        self.assertEqual(parse_techmeme("<html>redesign</html>", [], {}), [])


class MergeSignalsTestCase(unittest.TestCase):
    def test_keeps_the_best_of_each(self):
        old = {"hn_points": 90, "techmeme_position": 4, "techmeme_id": "a"}
        new = {"hn_points": 300, "techmeme_position": 9, "techmeme_id": "b", "lobsters_score": 7}

        self.assertEqual(
            merge_signals(old, new),
            {"hn_points": 300, "techmeme_position": 4, "techmeme_id": "a", "lobsters_score": 7},
        )

    def test_a_title_is_borrowed_only_while_nobody_has_the_real_one(self):
        borrowed = {"borrowed_title": 1}

        self.assertEqual(merge_signals(borrowed, borrowed), borrowed)
        self.assertEqual(merge_signals(borrowed, {}), {})
        self.assertEqual(merge_signals({"hn_points": 1}, borrowed), {"hn_points": 1})


class StoredSignalsTestCase(unittest.TestCase):
    def test_seeing_a_link_again_updates_votes_and_a_borrowed_title(self):
        article = {
            "source": "Example",
            "title": "Techmeme's words",
            "url": "https://example.com/a",
            "published_at": datetime.now(timezone.utc).isoformat(),
            "feed_excerpt": None,
            "signals": {"techmeme_position": 3, "borrowed_title": 1},
        }

        with (
            tempfile.TemporaryDirectory() as directory,
            patch.object(db, "DB_PATH", Path(directory) / "digest.db"),
        ):
            db.init_db()
            self.assertTrue(db.save_article(article))
            self.assertFalse(
                db.save_article({**article, "title": "Real title", "signals": {"hn_points": 50}})
            )
            self.assertFalse(
                db.save_article({**article, "title": "Edited later", "signals": {"hn_points": 80}})
            )
            stored = db.get_desk_articles(24)

        self.assertEqual(stored[0]["title"], "Real title")
        self.assertEqual(stored[0]["signals"], {"techmeme_position": 3, "hn_points": 80})


if __name__ == "__main__":
    unittest.main()
