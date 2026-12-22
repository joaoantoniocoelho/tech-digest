import runpy
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

runpy.run_path(str(Path(__file__).with_name("_bootstrap.py")))

from app.desk import group_stories, shortlist, story_weight

NOW = datetime(2026, 12, 21, 10, tzinfo=timezone.utc)
CONFIG = {
    "shortlist": 10,
    "own_sources": 2,
    "fresh_hours": 26,
    "late_story_weight": 6,
    "max_hacker_news_only": 3,
    "max_lobsters_only": 1,
    "unreadable_domains": ["wsj.com"],
}
# Titles need words of their own, as in real life, or they are the same story.
SUBJECTS = (
    "Postgres vacuum tuning guide",
    "Firefox drops legacy extensions",
    "Quantum chip error rates",
    "Kernel scheduler rewrite lands",
    "Satellite internet reaches Amazon villages",
    "Password manager breach details",
    "Browser engine written from scratch",
    "Solar farm hacked remotely",
)


def _link(title, url=None, source="site", hours_ago=2.0, **signals):
    return {
        "title": title,
        "url": url or f"https://{'-'.join(title.lower().split())}.com/",
        "source": source,
        "feed_excerpt": None,
        "signals": signals,
        "seen_at": NOW - timedelta(hours=hours_ago),
    }


class GroupStoriesTestCase(unittest.TestCase):
    def _groups(self, *articles):
        filler = [_link(subject) for subject in SUBJECTS]
        return [
            sorted(a["title"] for a in story)
            for story in group_stories([*articles, *filler])
            if story[0] not in filler
        ]

    def test_two_headlines_for_one_event_are_one_story(self):
        titles = [
            "OpenAI releases GPT-7 with agentic tool use",
            "GPT-7 with agentic tool use is here, OpenAI says",
        ]

        self.assertEqual(self._groups(*map(_link, titles)), [sorted(titles)])

    def test_a_shared_name_is_not_a_shared_event(self):
        titles = [
            "Google adds Gemini to Chrome on Android",
            "Gemini leaks private calendar invites, researchers find",
            "Linux 7.2 released",
            "Linux rootkit hides in containers",
        ]

        self.assertEqual(len(self._groups(*map(_link, titles))), 4)

    def test_funding_rounds_stay_apart(self):
        titles = [
            "Acme raises $50 million in Series B funding led by Sequoia",
            "Zenith raises $80 million in Series B funding led by Accel",
        ]

        self.assertEqual(len(self._groups(*map(_link, titles))), 2)

    def test_same_page_and_same_techmeme_story_are_joined(self):
        self.assertEqual(
            self._groups(
                _link("Meta apps go dark", "https://a.com/x?utm_source=1", techmeme_id="p1"),
                _link("Facebook, Instagram offline", "https://www.a.com/x/"),
                _link("Why half the world lost WhatsApp", techmeme_id="p1"),
            ),
            [
                [
                    "Facebook, Instagram offline",
                    "Meta apps go dark",
                    "Why half the world lost WhatsApp",
                ]
            ],
        )

    def test_a_roundup_never_enters(self):
        self.assertEqual(self._groups(_link("Digest: GPT-7, Azure outage and more")), [])


class WeightTestCase(unittest.TestCase):
    def test_votes_front_page_and_coverage_add_up(self):
        alone = [_link("Story", hn_points=300)]
        everywhere = [
            *alone,
            _link("Story at another site", techmeme_position=0, techmeme_coverage=12),
        ]

        self.assertGreater(story_weight(alone, {}), 0)
        self.assertGreater(story_weight(everywhere, {}), story_weight(alone, {}) + 4)
        self.assertEqual(
            story_weight([_link("Story", source="Lab blog")], {"Lab blog": 1.5}),
            1.5,
        )


class ShortlistTestCase(unittest.TestCase):
    def _titles(self, *articles, weights=None, **config):
        return [
            story["articles"][0]["title"]
            for story in shortlist(list(articles), {**CONFIG, **config}, weights or {}, NOW)
        ]

    def test_hacker_news_cannot_fill_the_list(self):
        voted = [
            _link(subject, hn_points=900 - place) for place, subject in enumerate(SUBJECTS[:6])
        ]
        news = _link(SUBJECTS[6], techmeme_position=20)

        self.assertEqual(self._titles(*voted, news), [*SUBJECTS[:3], SUBJECTS[6]])

    def test_own_sources_keep_places_even_without_votes(self):
        voted = [_link(s, techmeme_position=n) for n, s in enumerate(SUBJECTS[:5])]
        essay = _link(SUBJECTS[6], source="Blog")

        titles = self._titles(*voted, essay, weights={"Blog": 0.0}, shortlist=3)

        self.assertEqual(titles, [SUBJECTS[0], SUBJECTS[1], SUBJECTS[6]])

    def test_what_already_went_out_stays_out_with_all_its_coverage(self):
        delivered = {**_link("OpenAI releases GPT-7 with agentic tool use"), "delivered": True}
        again = _link("GPT-7 with agentic tool use is here, OpenAI says", hn_points=2000)

        self.assertEqual(
            self._titles(delivered, again, *(_link(s) for s in SUBJECTS[:2])),
            list(SUBJECTS[:2]),
        )

    def test_a_story_without_an_open_page_is_left_out(self):
        paid = _link("Paid scoop", "https://www.wsj.com/a", techmeme_position=0)
        borrowed = _link("Techmeme's words", techmeme_position=1, borrowed_title=1)

        self.assertEqual(self._titles(paid, borrowed), [])
        covered = [
            {**paid, "signals": {"techmeme_id": "p", "techmeme_position": 0}},
            _link("Open coverage", techmeme_id="p", techmeme_position=0),
        ]
        story = shortlist(covered, CONFIG, {}, NOW)[0]
        self.assertEqual([link["title"] for link in story["links"]], ["Open coverage"])

    def test_yesterdays_story_returns_only_if_it_grew(self):
        self.assertEqual(
            self._titles(
                _link(SUBJECTS[0], hours_ago=40, hn_points=80),
                _link(SUBJECTS[1], hours_ago=40, hn_points=3000, hn_comments=2000),
            ),
            [SUBJECTS[1]],
        )


if __name__ == "__main__":
    unittest.main()
