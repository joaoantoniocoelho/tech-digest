from datetime import datetime, timezone

from app.db import get_plan, init_db
from app.log import log_event
from app.newsroom import plan_edition
from app.processor import process_articles
from app.share import edition_date


def process_daily() -> dict:
    """Choose the day's stories, then label the chosen ones."""
    init_db()

    now = datetime.now(timezone.utc)
    texts = {finalist["id"]: finalist["text"] for finalist in plan_edition(now)}
    # The classifier only labels what may go out; nothing else needs it.
    articles = [
        {**article, "text": texts.get(article["id"])}
        for article in get_plan(edition_date(now))
        if not article["processed_at"]
    ]

    print()
    print(f"Stories chosen for the edition and its reserves: {len(texts)}")

    summary = process_articles(articles)
    summary["eligible"] = len(articles)

    print()
    print("Daily processing complete.")
    print(f"Processed successfully: {summary['processed']}")
    print(f"Failed/retrying: {summary['failed']}")
    log_event(
        "process_daily",
        eligible=len(articles),
        processed=summary["processed"],
        failed=summary["failed"],
    )

    return summary


def run_process_job() -> dict:
    started_at = datetime.now().astimezone()

    print()
    print("=" * 60)
    print(f"Daily classification started at: {started_at.isoformat(timespec='seconds')}")
    print("=" * 60)

    summary = process_daily()

    finished_at = datetime.now().astimezone()

    print()
    print("=" * 60)
    print(f"Daily classification finished at: {finished_at.isoformat(timespec='seconds')}")
    print("=" * 60)

    return summary


def main():
    from app.pipeline import run_cli

    run_cli("process")


if __name__ == "__main__":
    main()
