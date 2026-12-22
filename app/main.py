from collections.abc import Callable
from datetime import datetime

from app.content import read_page
from app.db import get_article_by_url, init_db, save_article
from app.filters import is_blocked_title
from app.links import clean_url, on_domain, source_sites
from app.log import log_event, redact_text
from app.newsroom import load_config, load_sources
from app.rss import fetch_feed
from app.signals import read_hacker_news, read_lobsters, read_techmeme


def _save(articles: list[dict], title_filters: dict) -> int:
    new = 0

    for article in articles:
        # Never deliverable, so not worth keeping.
        if not article["url"] or is_blocked_title(article["title"], title_filters):
            continue

        new += save_article(article)

    return new


def collect_feeds() -> int:
    title_filters = load_config().get("title_filters") or {}
    total_new = 0

    print()
    print("Collecting feeds...")

    for source in load_sources()["sources"]:
        print()
        print(f"Collecting: {source['name']}")

        feed_options = {}
        if "max_entries" in source:
            feed_options["max_entries"] = source["max_entries"]
        articles = fetch_feed(name=source["name"], url=source["url"], **feed_options)

        print(f"Found: {len(articles)} entries")

        new = _save([{**a, "url": clean_url(a["url"] or "")} for a in articles], title_filters)
        total_new += new

        print(f"New: {new}")

    print()
    print(f"Collection complete: {total_new} new articles")
    log_event("collect_feeds", new_articles=total_new)

    return total_new


def with_own_title(article: dict, unreadable_domains: list[str]) -> dict:
    """A link that came under someone else's headline, renamed to the page's own title.

    Looked up once, when the link is new. A page that does not tell its title
    keeps the borrowed one, counts as coverage, and is never delivered.
    """
    signals = article["signals"]

    if (
        not signals.get("borrowed_title")
        or on_domain(article["url"], unreadable_domains)
        or get_article_by_url(article["url"])
    ):
        return article

    title = read_page(article["url"]).title

    if not title:
        return article

    return {
        **article,
        "title": title,
        "feed_excerpt": article["title"],
        "signals": {k: v for k, v in signals.items() if k != "borrowed_title"},
    }


def collect_signals() -> int:
    """What the community is voting on, and what the tech front page leads with."""
    sources = load_sources()
    signals = sources["signals"]
    config = load_config()
    title_filters = config.get("title_filters") or {}
    unreadable = config["desk"]["unreadable_domains"]
    sites = source_sites(sources["sources"])
    readers: dict[str, Callable[[], list[dict]]] = {
        "hacker_news": lambda: read_hacker_news(sites),
        "lobsters": lambda: read_lobsters(sites),
        "techmeme": lambda: read_techmeme(signals["techmeme"], unreadable, sites),
    }
    total_new = 0

    for name, read in readers.items():
        if not signals.get(name):
            continue

        try:
            articles = [with_own_title(article, unreadable) for article in read()]
        except Exception as error:
            # One place being down must not cost the edition the others.
            log_event(
                "collect_signals",
                place=name,
                status="error",
                error=redact_text(f"{type(error).__name__}: {error}"),
            )
            continue

        new = _save(articles, title_filters)
        total_new += new
        log_event("collect_signals", place=name, status="ok", found=len(articles), new=new)

    return total_new


def run_collect() -> dict:
    started_at = datetime.now().astimezone()

    print()
    print("=" * 60)
    print(f"Run started at: {started_at.isoformat(timespec='seconds')}")
    print("=" * 60)

    init_db()
    total_new = collect_feeds() + collect_signals()

    finished_at = datetime.now().astimezone()

    print()
    print("=" * 60)
    print(f"Run finished at: {finished_at.isoformat(timespec='seconds')}")
    print("=" * 60)

    return {"new_articles": total_new}


def main():
    from app.pipeline import run_cli

    run_cli("collect")


if __name__ == "__main__":
    main()
