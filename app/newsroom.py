"""Plan the day's edition: shortlist, editor, and a look at every chosen page."""

import re
from datetime import datetime, timezone
from pathlib import Path

import yaml

from app import editor
from app.content import Page, read_page
from app.db import get_desk_articles, get_recently_delivered, save_plan
from app.desk import shortlist
from app.filters import is_blocked_title
from app.log import log_event, redact_text
from app.share import edition_date

CONFIG_PATH = Path("config/digest.yaml")
SOURCES_PATH = Path("config/sources.yaml")
MAX_PAGES_PER_STORY = 3

# The editor also marks AI stories. This catches the ones it forgets, so the
# limit in config/digest.yaml holds.
_AI = re.compile(
    r"\b(a\.?i|ia|llms?|gpt|chatgpt|openai|anthropic|claude|gemini|copilot|deepseek|"
    r"mistral|hugging face|ai agents?|agentic)\b|\bgpt-",
    re.I,
)


def load_config() -> dict:
    with CONFIG_PATH.open() as file:
        return yaml.safe_load(file)


def load_sources() -> dict:
    with SOURCES_PATH.open() as file:
        return yaml.safe_load(file)


def source_weights(sources: list[dict]) -> dict[str, float]:
    return {source["name"]: float(source.get("weight", 0)) for source in sources}


def is_open(page: Page, link: dict, config: dict, known_sources: dict[str, float]) -> bool:
    """Whether a reader who clicks the link gets something to read."""
    if page.paywalled:
        return False

    if page.language and page.language not in config["languages"]:
        return False

    if page.text and len(page.text) >= config["minimum_page_text"]:
        return True

    # Some sites refuse servers and open fine in a browser: trust our own
    # sources and pages people on Hacker News evidently read.
    return page.refused and (
        link["source"] in known_sources or bool((link.get("signals") or {}).get("hn_points"))
    )


def _by_weight(stories: list[dict], weights: dict[str, float]) -> list[dict]:
    """The edition without an editor: the biggest stories first."""
    return [
        {
            "story": story,
            "links": editor.link_order(story["links"], weights),
            "kind": "noticia",
            "ai": False,
            "must": False,
            "reason": "",
        }
        for story in stories
    ]


def _finalist(pick: dict, desk_config: dict, weights: dict[str, float], read) -> dict | None:
    for link in pick["links"][:MAX_PAGES_PER_STORY]:
        page = read(link["url"])

        if not is_open(page, link, desk_config, weights):
            continue

        story = pick["story"]
        return {
            **link,
            "title": " ".join(link["title"].split()),
            "text": page.text,
            "desk": {
                "kind": pick["kind"],
                "ai": pick["ai"] or _AI.search(link["title"]) is not None,
                "must": pick["must"],
                "hacker_news_only": story["hacker_news_only"],
                "lobsters_only": story["lobsters_only"],
                "weight": story["weight"],
                "reason": pick["reason"],
            },
        }

    return None


def choose_finalists(
    articles: list[dict],
    delivered: list[dict],
    config: dict,
    sources: list[dict],
    now: datetime,
    read=read_page,
) -> list[dict]:
    """The day's best stories in order, each with a page anyone can open."""
    desk_config = config["desk"]
    weights = source_weights(sources)
    told = [
        {**a, "source": "", "signals": {}, "seen_at": now, "delivered": True} for a in delivered
    ]
    stories = shortlist(articles + told, desk_config, weights, now)

    if not stories:
        return []

    try:
        picks = editor.rank(stories, weights, [a["title"] for a in delivered], now)
        status = "ok"
    except Exception as error:
        # An edition chosen by weight alone beats no edition.
        picks, status = [], "fallback"
        log_event("editor", status=status, error=redact_text(f"{type(error).__name__}: {error}"))

    told_today = {number for pick in picks for number in (pick["number"], *pick["same_as"])}
    reserves = _by_weight(
        [story for n, story in enumerate(stories, start=1) if n not in told_today], weights
    )
    finalists: list[dict] = []
    closed = 0

    for place, pick in enumerate([*picks, *reserves]):
        # Reserves only cover for an editor that failed or came up short.
        covering = bool(picks) and place >= len(picks)

        if len(finalists) >= (config["maximum_articles"] if covering else editor.FINALISTS):
            break

        finalist = _finalist(pick, desk_config, weights, read)

        if finalist is None:
            closed += 1
            continue

        finalists.append(finalist)

    if picks:
        try:
            finalists = editor.close(finalists)
        except Exception as error:
            # The first pass already left a good order.
            status = "first_pass"
            log_event(
                "editor", status=status, error=redact_text(f"{type(error).__name__}: {error}")
            )

    log_event(
        "newsroom",
        editor=status,
        articles=len(articles),
        stories=len(stories),
        picks=len(picks),
        finalists=len(finalists),
        closed_pages=closed,
    )
    return finalists


def plan_edition(now: datetime | None = None) -> list[dict]:
    now = now or datetime.now(timezone.utc)
    config = load_config()
    sources = load_sources()["sources"]
    title_filters = config.get("title_filters") or {}
    lookbacks = {s["name"]: s["lookback_hours"] for s in sources if "lookback_hours" in s}
    articles = [
        article
        for article in get_desk_articles(config["processing_lookback_hours"], lookbacks, now)
        if not is_blocked_title(article["title"], title_filters)
    ]
    delivered = get_recently_delivered(config["dedup_lookback_days"])
    finalists = choose_finalists(articles, delivered, config, sources, now)
    save_plan(edition_date(now), finalists)

    return finalists
