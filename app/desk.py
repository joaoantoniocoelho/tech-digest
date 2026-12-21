"""The news desk: turn loose links into stories and order them by what mattered.

A story is one event with every link that covers it. Its weight comes from
outside evidence (votes, front pages, how many outlets ran it), never from the
subject. The editor (`app/editor.py`) reads this shortlist and picks the
edition; without the editor the same order is what goes out.
"""

import math
import re
from collections import Counter
from datetime import datetime, timedelta, timezone

from app.links import host, on_domain, url_key

SAME_STORY_SIMILARITY = 0.55
# Below this a shared name ("Gemini", "Linux") would merge different stories.
SAME_STORY_SHARED_WORDS = 3

_WORD = re.compile(r"[a-z0-9][a-z0-9.+#-]*[a-z0-9+#]|[a-z0-9]")
_COMMON_WORDS = (
    "a an and are as at be been but by can could for from get gets has have how i if in into is it "
    "its just let lets may more most new no not now of off on one or our out over s say says so "
    "still t than that the their them they this to up use uses using via was we were what when "
    "which who why will with without you your a o os as um uma de do da dos das em no na nos nas "
    "para por com que e ou se ao mais sobre como novo nova diz vai "
    # Every funding round is written the same way; only the names tell them apart.
    "raise raises raised funding series seed round led valuation million billion startup which "
    "company milhões bilhões bilhão"
)
_STOPWORDS = frozenset(_COMMON_WORDS.split())
# A link that sums up the day talks about every story and would glue them together.
_ROUNDUP = re.compile(
    r"^(digest|daily digest|morning brief|briefing|podcast)\b|everything that happened|"
    r"\b(this|the) week in\b|week in review|news roundup|newsletter|resumo d[oa]",
    re.I,
)


def words(title: str) -> set[str]:
    return {word for word in _WORD.findall(title.casefold()) if word not in _STOPWORDS}


class _Groups:
    def __init__(self, size: int):
        self._parent = list(range(size))

    def find(self, item: int) -> int:
        while self._parent[item] != item:
            self._parent[item] = self._parent[self._parent[item]]
            item = self._parent[item]
        return item

    def join(self, first: int, second: int) -> None:
        self._parent[self.find(second)] = self.find(first)


def _similarity(first: set[str], second: set[str], weights: dict[str, float]) -> float:
    shared = first & second

    if len(shared) < SAME_STORY_SHARED_WORDS:
        return 0.0

    # Against the shorter title: a long headline still matches a terse one.
    smaller = min(sum(weights[w] for w in first), sum(weights[w] for w in second))
    return sum(weights[word] for word in shared) / smaller


def group_stories(articles: list[dict]) -> list[list[dict]]:
    """Articles about the same event, together."""
    articles = [article for article in articles if not _ROUNDUP.search(article["title"])]
    groups = _Groups(len(articles))
    first_with: dict[str, int] = {}
    titles = [words(article["title"]) for article in articles]

    for index, article in enumerate(articles):
        keys = [url_key(article["url"])]
        techmeme_id = (article.get("signals") or {}).get("techmeme_id")

        if techmeme_id:
            keys.append(f"techmeme:{techmeme_id}")

        for key in keys:
            groups.join(first_with.setdefault(key, index), index)

    frequency = Counter(word for title in titles for word in title)
    weights = {word: math.log(1 + len(articles) / count) for word, count in frequency.items()}
    by_word: dict[str, list[int]] = {}

    for index, title in enumerate(titles):
        # Only words rare enough to point at an event are worth comparing on.
        rare = [word for word in title if frequency[word] <= max(8, len(articles) // 50)]
        others = {other for word in rare for other in by_word.get(word, [])}

        for other in others:
            if _similarity(title, titles[other], weights) >= SAME_STORY_SIMILARITY:
                groups.join(other, index)

        for word in rare:
            by_word.setdefault(word, []).append(index)

    stories: dict[int, list[dict]] = {}

    for index, article in enumerate(articles):
        stories.setdefault(groups.find(index), []).append(article)

    return list(stories.values())


def _best(story: list[dict], signal: str, default: int = 0) -> int:
    return max(
        ((article.get("signals") or {}).get(signal) or default for article in story),
        default=default,
    )


def _position(story: list[dict]) -> int | None:
    positions = [
        article["signals"]["techmeme_position"]
        for article in story
        if (article.get("signals") or {}).get("techmeme_position") is not None
    ]
    return min(positions, default=None)


def outlets(story: list[dict]) -> int:
    return len({host(article["url"]) for article in story})


def story_weight(story: list[dict], source_weights: dict[str, float]) -> float:
    """How much the world outside this app cared about the story."""
    points = _best(story, "hn_points")
    comments = _best(story, "hn_comments")
    position = _position(story)
    weight = 1.4 * math.log2(1 + (points + comments / 2) / 60)
    weight += 1.2 * math.log2(1 + _best(story, "lobsters_score") / 25)

    if position is not None:
        weight += max(0.5, 3.5 - position * 0.12)
        weight += 0.5 * math.log2(1 + _best(story, "techmeme_coverage"))

    weight += 0.8 * math.log2(outlets(story))
    weight += max(source_weights.get(article["source"], 0.0) for article in story)
    return round(weight, 2)


def is_found_only_by(story: list[dict], signal: str) -> bool:
    """Whether every link of the story came from one aggregator."""
    return all(
        set(article.get("signals") or {}) and _only(article["signals"], signal) for article in story
    )


def _only(signals: dict, prefix: str) -> bool:
    return all(name.startswith(prefix) for name in signals)


def linkable(story: list[dict], blocked_domains: list[str]) -> list[dict]:
    """Links the edition may use: open to any reader, with the page's own title."""
    return [
        article
        for article in story
        if not article.get("delivered")
        and not (article.get("signals") or {}).get("borrowed_title")
        and not on_domain(article["url"], blocked_domains)
    ]


def shortlist(
    articles: list[dict],
    config: dict,
    source_weights: dict[str, float],
    now: datetime | None = None,
) -> list[dict]:
    """The stories worth an editor's time, heaviest first.

    Articles marked `delivered` went out in the last days; every story they
    belong to is already told and stays out.
    """
    now = now or datetime.now(timezone.utc)
    blocked = config.get("unreadable_domains") or []
    limits = {"hn": config["max_hacker_news_only"], "lobsters": config["max_lobsters_only"]}
    fresh_after = now - timedelta(hours=config["fresh_hours"])
    found: list[dict] = []

    for group in group_stories(articles):
        links = linkable(group, blocked)

        if not links or any(article.get("delivered") for article in group):
            continue

        weight = story_weight(group, source_weights)
        newest = max(article["seen_at"] for article in group)

        # An older story comes back only if it grew into something big.
        if newest < fresh_after and weight < config["late_story_weight"]:
            continue

        found.append(
            {
                "weight": weight,
                "articles": group,
                "links": links,
                "hacker_news_only": is_found_only_by(group, "hn_"),
                "lobsters_only": is_found_only_by(group, "lobsters_"),
                "seen_at": newest,
            }
        )

    found.sort(key=lambda story: -story["weight"])
    chosen: list[dict] = []
    counts = {"hn": 0, "lobsters": 0}
    # Good reading rarely gets votes the same morning, so the sources we
    # chose ourselves keep some places on the list.
    own = [s for s in found if any(a["source"] in source_weights for a in s["articles"])]
    reserved = own[: config["own_sources"]]
    places = config["shortlist"] - len(reserved)

    for story in found:
        if story in reserved:
            continue

        only = "hn" if story["hacker_news_only"] else "lobsters" if story["lobsters_only"] else None

        if only is not None:
            if counts[only] >= limits[only]:
                continue
            counts[only] += 1

        chosen.append(story)

        if len(chosen) >= places:
            break

    return sorted(chosen + reserved, key=lambda story: -story["weight"])
