"""Places where the tech community votes on what matters today.

Each reader returns article metadata plus `signals`: what that community said
about the link. An aggregator is a signal and a way to find a page; the source
shown to the reader is always the site that published it.
"""

import re
import time
from datetime import datetime, timedelta, timezone
from html import unescape

import httpx

from app.links import clean_url, on_domain, site_name

TIMEOUT_SECONDS = 20.0
RETRY_WAITS_SECONDS = (2, 6)
USER_AGENT = "tech-digest/0.1 (https://github.com/joaoantoniocoelho/tech-digest)"

HACKER_NEWS_URL = "https://hn.algolia.com/api/v1/search_by_date"
HACKER_NEWS_HOURS = 48
HACKER_NEWS_MINIMUM_POINTS = 40
LOBSTERS_URL = "https://lobste.rs/hottest.json"

_TAG = re.compile(r"<[^>]+>")
_ITEM = re.compile(r'<DIV CLASS="(?:last )?item"')
_LEAD = re.compile(
    r'<CITE>(?P<cite>.*?)</CITE>.*?pml="(?P<id>\w+)".*?'
    r'CLASS="ourh" HREF="(?P<url>[^"]+)">(?P<title>.*?)</A>(?P<text>.*?)</DIV>',
    re.S,
)
_RELATED = re.compile(
    r'<DIV CLASS="di"><CITE>(?P<cite>.*?):?</CITE>\s*(?:&nbsp;)?\s*'
    r'<A HREF="(?P<url>[^"]+)">(?P<title>.*?)</A>',
    re.S,
)
_MORE = re.compile(r'More:</SPAN>&nbsp;<span class="bls">(.*?)</span>', re.S)


def _get(url: str, params: dict | None = None) -> httpx.Response:
    for wait in (*RETRY_WAITS_SECONDS, None):
        try:
            response = httpx.get(
                url,
                params=params,
                follow_redirects=True,
                timeout=TIMEOUT_SECONDS,
                headers={"User-Agent": USER_AGENT},
            )
            response.raise_for_status()
            return response
        except httpx.HTTPError:
            # These sites refuse the odd request under load; losing one would
            # cost the edition its best signal.
            if wait is None:
                raise
            time.sleep(wait)

    raise AssertionError("unreachable")


def _plain(value: str) -> str:
    return " ".join(unescape(_TAG.sub("", value)).split())


def read_hacker_news(sites: dict[str, str], now: datetime | None = None) -> list[dict]:
    """Every story of the last two days people voted for, not only today's front page."""
    since = (now or datetime.now(timezone.utc)) - timedelta(hours=HACKER_NEWS_HOURS)
    hits = _get(
        HACKER_NEWS_URL,
        {
            "tags": "story",
            "hitsPerPage": 1000,
            "numericFilters": (
                f"created_at_i>={int(since.timestamp())},points>={HACKER_NEWS_MINIMUM_POINTS}"
            ),
        },
    ).json()["hits"]

    return [
        {
            "source": site_name(hit["url"], sites),
            "title": hit["title"],
            "url": clean_url(hit["url"]),
            "published_at": hit["created_at"],
            "feed_excerpt": None,
            "signals": {
                "hn_points": hit.get("points") or 0,
                "hn_comments": hit.get("num_comments") or 0,
            },
        }
        for hit in hits
        if hit.get("url") and hit.get("title")
    ]


def read_lobsters(sites: dict[str, str]) -> list[dict]:
    return [
        {
            "source": site_name(story["url"], sites),
            "title": story["title"],
            "url": clean_url(story["url"]),
            "published_at": story["created_at"],
            "feed_excerpt": None,
            "signals": {"lobsters_score": story.get("score") or 0},
        }
        for story in _get(LOBSTERS_URL).json()
        if story.get("url") and story.get("title")
    ]


def _outlet(cite: str, url: str, sites: dict[str, str]) -> str:
    known = site_name(url, sites)

    if known in sites.values():
        return known

    # "Bill Mann / CyberInsider" names the author first.
    return _plain(cite).rstrip(":").split(" / ")[-1].strip() or known


def parse_techmeme(
    html: str,
    blocked_domains: list[str],
    sites: dict[str, str],
    related_limit: int = 4,
) -> list[dict]:
    """Techmeme's front page, in order: each story and who else covered it.

    The lead link is often behind a paywall, so readable coverage of the same
    story comes along, tied to it by the story id.
    """
    page = html.split('ID="topcol1"', 1)[-1]
    articles = []

    for position, block in enumerate(_ITEM.split(page)[1:]):
        lead = _LEAD.search(block)

        if lead is None:
            continue

        more = _MORE.search(block)
        signals = {
            "techmeme_id": lead["id"],
            "techmeme_position": position,
            "techmeme_coverage": more[1].count("<A ") if more else 0,
        }
        articles.append(
            {
                "source": _outlet(lead["cite"], unescape(lead["url"]), sites),
                "title": _plain(lead["title"]),
                "url": clean_url(unescape(lead["url"])),
                "published_at": None,
                "feed_excerpt": _plain(lead["text"]).strip(" \u2014") or None,
                # Techmeme writes its own headline for the lead link; the page's
                # real title replaces it when the page is read.
                "signals": {**signals, "borrowed_title": 1},
            }
        )
        related = [
            match
            for match in _RELATED.finditer(block)
            if not on_domain(unescape(match["url"]), blocked_domains)
        ]
        articles.extend(
            {
                "source": _outlet(match["cite"], unescape(match["url"]), sites),
                "title": _plain(match["title"]),
                "url": clean_url(unescape(match["url"])),
                "published_at": None,
                "feed_excerpt": None,
                "signals": signals,
            }
            for match in related[:related_limit]
        )

    return articles


def read_techmeme(url: str, blocked_domains: list[str], sites: dict[str, str]) -> list[dict]:
    return parse_techmeme(_get(url).text, blocked_domains, sites)


def merge_signals(old: dict, new: dict) -> dict:
    """What we know about a link after seeing it again."""
    merged = {**new, **old}

    for name in old.keys() & new.keys():
        if name == "techmeme_position":
            merged[name] = min(old[name], new[name])
        elif name != "techmeme_id":
            merged[name] = max(old[name], new[name])

    if "borrowed_title" in merged and not ("borrowed_title" in old and "borrowed_title" in new):
        del merged["borrowed_title"]

    return merged
