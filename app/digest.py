import argparse
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

import yaml

from app.classifier import is_duplicate_story
from app.db import (
    get_plan,
    get_recently_delivered,
    init_db,
)
from app.email import (
    FEATURED_LABEL,
    NOTE_CTA,
    NOTE_LABEL,
    SHARE_LINE,
    SHARE_LINK_LABEL,
    SHARE_TITLE,
    WELCOME_FIRST,
    WELCOME_LATEST,
    WELCOME_LINES,
    WELCOME_SUBJECT,
    digest_share_links,
    localized_topic,
)
from app.log import log_event
from app.notes import note_paragraphs
from app.share import edition_date

CONFIG_PATH = Path("config/digest.yaml")
# The editor's kind for articles and analysis (app/editor.py).
READ_KIND = "leitura"
SECURITY_KIND = "seguranca"


def load_digest_config() -> dict:
    with CONFIG_PATH.open() as file:
        return yaml.safe_load(file)


def _is_repeat(candidate: dict, known: list[dict]) -> bool:
    title = " ".join(candidate["title"].split()).casefold()

    if any(title == " ".join(article["title"].split()).casefold() for article in known):
        return True

    if not known:
        return False

    try:
        return is_duplicate_story(candidate, known)
    except Exception as error:
        # The desk and the editor already compared the stories; this last check
        # being offline is no reason to send nothing.
        log_event("duplicate_check", status="error", error=type(error).__name__)
        return False


def select_edition(
    finalists: list[dict],
    maximum_articles: int,
    limits: dict,
    is_repeat: Callable[[dict, list[dict]], bool],
) -> list[dict]:
    """The edition out of the editor's ranked finalists, limits applied."""
    articles: list[dict] = []
    skipped: list[dict] = []
    weak: list[dict] = []

    def count(flag: Callable[[dict], bool]) -> int:
        return sum(bool(flag(article)) for article in articles)

    def is_over_limit(article: dict) -> bool:
        desk = article["desk"]
        max_ai = limits["max_ai"] + bool(desk.get("must"))

        return (
            (bool(desk.get("ai")) and count(lambda a: a["desk"].get("ai")) >= max_ai)
            or (
                desk.get("kind") == READ_KIND
                and count(lambda a: a["desk"].get("kind") == READ_KIND) >= limits["max_reads"]
            )
            or count(lambda a: a["source"] == article["source"]) >= limits["max_per_source"]
            or (
                bool(desk.get("hacker_news_only"))
                and count(lambda a: a["desk"].get("hacker_news_only"))
                >= limits["max_hacker_news_only"]
            )
            or (
                desk.get("kind") == SECURITY_KIND
                and count(lambda a: a["desk"].get("kind") == SECURITY_KIND)
                >= limits["max_security"]
            )
            or (
                bool(desk.get("lobsters_only"))
                and count(lambda a: a["desk"].get("lobsters_only")) >= limits["max_lobsters_only"]
            )
        )

    def is_weak(article: dict) -> bool:
        score = article["desk"].get("score")
        return score is not None and score < limits["minimum_score"]

    for finalist in finalists:
        if len(articles) >= maximum_articles:
            break

        # A weak story only gets in after the good ones a limit skipped.
        if is_weak(finalist):
            weak.append(finalist)
        elif is_over_limit(finalist):
            skipped.append(finalist)
        elif not is_repeat(finalist, articles):
            articles.append(finalist)

    def is_past_hard_limit(article: dict) -> bool:
        desk = article["desk"]

        return (
            bool(desk.get("hacker_news_only"))
            and count(lambda a: a["desk"].get("hacker_news_only"))
            >= limits["hacker_news_hard_limit"]
        ) or (
            bool(desk.get("ai")) and count(lambda a: a["desk"].get("ai")) >= limits["ai_hard_limit"]
        )

    for finalist in [*skipped, *weak]:
        if len(articles) >= maximum_articles:
            break

        if is_past_hard_limit(finalist):
            continue

        if not is_repeat(finalist, articles):
            articles.append(finalist)

    # The first one names the email: a fact, not an essay nor a question.
    order = [a for a in finalists if a in articles]
    news = [a for a in order if a["desk"].get("kind") != READ_KIND]
    lead = next((a for a in news if "?" not in a["title"]), news[0] if news else None)

    return [lead, *(a for a in order if a is not lead)] if lead else order


def build_digest(day: str | None = None) -> dict:
    init_db()
    config = load_digest_config()
    finalists = get_plan(day or edition_date(datetime.now().astimezone()))
    recently_delivered = get_recently_delivered(config["dedup_lookback_days"])
    articles = select_edition(
        finalists,
        config["maximum_articles"],
        config["edition"],
        lambda candidate, chosen: _is_repeat(candidate, chosen + recently_delivered),
    )
    log_event(
        "digest_build",
        candidates=len(finalists),
        selected=len(articles),
        ai=sum(bool(a["desk"].get("ai")) for a in articles),
        reads=sum(a["desk"].get("kind") == READ_KIND for a in articles),
        hacker_news_only=sum(bool(a["desk"].get("hacker_news_only")) for a in articles),
    )

    return {"lookback_hours": config["lookback_hours"], "articles": articles}


def render_text_digest(
    digest: dict,
    show_score: bool = True,
    show_topics: bool = True,
    sent_at: datetime | None = None,
    unsubscribe_url: str | None = None,
) -> str:
    articles = digest["articles"]
    lookback_hours = digest["lookback_hours"]

    lines = [
        "Tech Digest",
        f"seleção das últimas {lookback_hours} horas",
        "",
    ]

    if not articles:
        lines.append("nenhum artigo nesta edição.")
        if unsubscribe_url:
            lines.append("")
            lines.append(f"Cancelar inscrição: {unsubscribe_url}")

        return "\n".join(lines)

    lines.append(
        "1 artigo selecionado" if len(articles) == 1 else f"{len(articles)} artigos selecionados"
    )

    lines.append("")

    note = digest.get("note")

    if note:
        lines.extend([NOTE_LABEL, note["title"], ""])
        for paragraph in note_paragraphs(note["intro"]):
            lines.extend([paragraph, ""])
        if note.get("url"):
            lines.extend([f"{NOTE_CTA}: {note['url']}", ""])
        lines.extend(["=" * 60, ""])

    for index, article in enumerate(
        articles,
        start=1,
    ):
        if index == 1 and len(articles) > 1:
            lines.append(FEATURED_LABEL)

        title_line = f"{index}. {article.get('title_pt_br') or article['title']}"

        if show_score:
            title_line += f" [{article['relevance_score']}]"

        lines.append(title_line)
        lines.append("")

        why_interesting = (article["why_interesting"] or "").strip()

        if why_interesting:
            lines.append("Assunto: " + localized_topic(why_interesting))
            lines.append("")

        lines.append(f"Fonte: {article['source']}")

        if show_topics and article["topics"]:
            lines.append(
                "Tópicos: " + ", ".join(localized_topic(topic) for topic in article["topics"])
            )

        lines.append(article["url"])

        if index != len(articles):
            lines.append("")
            lines.append("-" * 60)
            lines.append("")

    if sent_at:
        links = digest_share_links(sent_at)
        lines.extend(
            [
                "",
                "",
                SHARE_TITLE,
                SHARE_LINE,
                f"{SHARE_LINK_LABEL}: {links['link']}",
                f"X: {links['x']}",
                f"LinkedIn: {links['linkedin']}",
            ]
        )

    if unsubscribe_url:
        lines.append("")
        lines.append(f"Cancelar inscrição: {unsubscribe_url}")

    return "\n".join(lines)


def render_text_welcome(
    edition: dict | None,
    show_score: bool = False,
    show_topics: bool = False,
    unsubscribe_url: str | None = None,
) -> str:
    lines = [
        WELCOME_SUBJECT,
        "",
        *WELCOME_LINES,
        "",
    ]
    edition = edition or {}
    articles = edition.get("articles") or []

    if not articles:
        lines.append(WELCOME_FIRST)
        if unsubscribe_url:
            lines.append("")
            lines.append(f"Cancelar inscrição: {unsubscribe_url}")
        return "\n".join(lines)

    lines.append(WELCOME_LATEST)
    lines.append("")
    lines.append("=" * 60)
    lines.append("")
    lines.append(
        render_text_digest(
            digest={
                "lookback_hours": edition.get("lookback_hours", 24),
                "articles": articles,
            },
            show_score=show_score,
            show_topics=show_topics,
            unsubscribe_url=unsubscribe_url,
        )
    )
    return "\n".join(lines)


def sample_note() -> dict:
    return {
        "title": "The agent shouldn't judge its own code",
        "url": "https://www.joaoac.com/blog/the-agent-shouldnt-judge-its-own-code",
        "intro": (
            "Placeholder intro for the preview. The real note is written and approved "
            "by hand, in the author's own words.\n\n"
            "A second short paragraph shows how the spacing looks before the "
            "curated reads start."
        ),
    }


def sample_digest() -> dict:
    return {
        "lookback_hours": 24,
        "articles": [
            {
                "title": "Formal methods with Hillel Wayne",
                "url": "https://newsletter.pragmaticengineer.com/p/formal-methods",
                "source": "The Pragmatic Engineer",
                "published_at": "2026-09-22T15:00:00+00:00",
                "why_interesting": "Software engineering",
                "relevance_score": 91,
                "topics": ["Formal methods"],
            },
            {
                "title": "The last six months in LLMs, in five minutes",
                "url": "https://simonwillison.net/2026/Sep/22/llms/",
                "source": "Simon Willison",
                "published_at": "2026-09-22T18:30:00+00:00",
                "why_interesting": "AI models",
                "relevance_score": 88,
                "topics": ["Language models"],
            },
            {
                "title": "What changed in SQLite this year",
                "url": "https://sqlite.org/changes.html",
                "source": "SQLite",
                "published_at": "2026-09-23T11:00:00+00:00",
                "why_interesting": "Databases · Systems",
                "relevance_score": 76,
                "topics": ["Databases"],
            },
        ],
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Preview the daily Tech Digest.",
    )
    parser.add_argument(
        "--html",
        metavar="PATH",
        help="Write an HTML preview to this file.",
    )
    parser.add_argument(
        "--sample",
        action="store_true",
        help="Use sample articles instead of the database.",
    )
    parser.add_argument(
        "--note",
        action="store_true",
        help="Include a sample authorial note.",
    )
    args = parser.parse_args(argv)

    config = load_digest_config()
    show_score = config.get("show_score", True)
    show_topics = config.get("show_topics", True)

    digest = sample_digest() if args.sample else build_digest()

    if args.note:
        digest = {**digest, "note": sample_note()}

    output = render_text_digest(
        digest=digest,
        show_score=show_score,
        show_topics=show_topics,
    )

    print()
    print(output)
    print()

    if not args.html:
        return

    from datetime import datetime

    from app.email import render_html_digest

    html_digest = render_html_digest(
        digest=digest,
        show_score=show_score,
        show_topics=show_topics,
        sent_at=datetime.now().astimezone(),
        unsubscribe_url=("https://digest.joaoac.com/unsubscribe/preview"),
    )
    path = Path(args.html)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(html_digest, encoding="utf-8")
    print(f"HTML preview written to {path}")


if __name__ == "__main__":
    main()
