# Tech Digest

A daily technology digest powered by AI classification, deterministic ranking, and semantic deduplication.

Tech Digest collects articles from selected technology sources, uses [TypeSafe Jev](https://typesafe.ai) for structured classification, ranks them against an explicit interest profile, removes repeated coverage of the same stories, and delivers a concise daily edition by email.

The goal is not to summarize the internet.

The goal is to answer a much simpler question:

> Which links are actually worth opening?

Public site: [digest.joaoac.com](https://digest.joaoac.com)

## Goals

Tech Digest is designed to:

- collect technology articles automatically throughout the day;
- classify recent articles using structured model decisions;
- rank them using deterministic scoring;
- make major developments difficult to miss;
- collapse repeated coverage of the same underlying story;
- avoid republishing or permanently storing article content;
- deliver a small daily digest by email.

The final digest is intentionally lightweight.

Each recommended article contains roughly:

```text
Article title

Why: AI agents · Developer tools · AI research

Source
Link
```

The original article remains the destination.

## Principles

### AI where it helps, deterministic logic where it matters

Jev is used for decisions that benefit from semantic understanding, such as:

- identifying which interests are present in an article;
- evaluating article importance;
- determining whether two articles cover the same underlying story.

The final relevance score is not generated directly by the model.

Instead, structured classification outputs are passed to deterministic Python scoring logic.

This keeps ranking inspectable, reproducible, and easy to tune.

### Do not republish articles

Full article text is used temporarily during classification and is not persisted in the database.

Persisted article data contains metadata and derived information such as:

- relevance score;
- topics;
- compact explanations of why the article is relevant;
- processing and delivery state.

Article content remains at the original publisher.

### Filter, do not summarize

Tech Digest is primarily a reading filter.

It is designed to reduce information overload instead of creating another large body of generated text.

The output should make it easier to decide what deserves attention, not replace the original article.

### Explicit editorial behavior

The system has an explicit interest profile rather than asking a model to decide vaguely whether something is "interesting."

Articles are classified against features such as:

- major AI model developments;
- AI agents;
- software engineering;
- developer tools;
- security;
- engineering culture;
- technology business strategy;
- AI research;
- infrastructure;
- privacy.

Feature definitions, weights, inclusion rules, exclusions, and selected score floors are stored in configuration and can be inspected directly.

### One digest, one audience

Tech Digest sends one shared daily edition in Brazilian Portuguese, including welcome emails and plain-text alternatives. Original headlines remain available alongside optional translations. Approved author notes retain their original wording. The website serves Portuguese at the root and English under `/en`.

Subscribers do not receive individually personalized rankings.

The editorial profile belongs to the digest itself, and every active subscriber receives the same final selection.

## Architecture

```text
Selected sources
      |
      |  periodic collection
      v
Feed Collector
      |
      v
SQLite metadata
      |
      |  daily processing window
      v
Article URL
      |
      v
HTTPX + Trafilatura
      |
      |  RSS excerpt fallback when needed
      v
Temporary article text
      |
      v
TypeSafe Jev
      |
      v
Structured feature scores
      |
      v
Deterministic Python scoring
      |
      v
Ranked candidates
      |
      v
Jev semantic deduplication
      |
      v
Top 8
      |
      v
HTML email
      |
      v
Active subscribers
```

Collection, classification, ranking, deduplication, and delivery are separate responsibilities.

The collector stores article metadata and RSS excerpts. It does not classify articles.

The daily processor selects eligible unprocessed articles from the configured publication window and classifies them sequentially.

Article text exists only during processing and is discarded afterward.

The digest builder ranks eligible articles, considers a larger candidate pool, removes repeated coverage of the same stories, and fills the final edition with up to five articles, the first one featured.

## Classification

Each article is evaluated using TypeSafe Jev `system_one`.

Jev produces typed scores for the configured interests and for overall article importance.

Feature strengths are discretized into:

```text
0 = does not meaningfully apply
1 = explicitly present but secondary
2 = central to the article
```

Importance is classified separately.

The classifier is intentionally conservative:

- features require direct evidence;
- adjacent topics should not activate a feature;
- uncertainty favors the lower strength;
- article importance is independent from the interest profile.

The result is a structured feature vector rather than free-form model-generated ranking.

## Relevance Scoring

Relevance is calculated deterministically in Python.

The scoring layer combines:

- configured feature weights;
- feature strengths;
- diminishing contributions from additional matches;
- article importance;
- negative-interest penalties;
- explicit score floors for selected high-priority direct matches.

A direct match on a high-priority feature can define a minimum score without changing the classifier itself.

This is used for editorial rules such as making genuinely major AI model releases very likely to reach the final digest.

See [Relevance Scoring](docs/relevance-scoring.md) for the complete scoring model.

## Semantic Deduplication

Ranking and deduplication are separate stages.

The system first builds a ranked candidate pool.

Jev then compares candidate stories semantically to determine whether multiple links are primarily about the same underlying event, release, incident, or development.

Python keeps the preferred representative deterministically and continues filling the digest until it reaches the configured maximum.

This prevents repeated coverage from consuming multiple slots while still allowing distinct analysis or follow-up pieces to compete independently.

The comparison also covers the stories delivered in the last three days, so the same story does not return in a later edition.

Before that, fixed editorial rules cap how many articles one source can place in an edition (three for Hacker News) and drop job posts, profane titles, resurfaced old posts, and all but one "Show HN" per edition. See [Relevance Scoring](docs/relevance-scoring.md#editorial-rules).

## Content Acquisition

The preferred path is:

```text
Article URL
→ HTTPX
→ Trafilatura
→ article text
```

If direct extraction fails, Tech Digest can use a sufficiently informative RSS excerpt.

If neither source is usable, the article is retried before falling back to conservative metadata-only classification using its title and URL.

This keeps the pipeline resilient without requiring browser automation or storing publisher content.

## Sources

Sources are configured in `config/sources.yaml`.

The current mix includes:

- Hacker News and Lobsters, capped per edition;
- engineering and technology newsletters;
- first-hand technical blogs (Simon Willison, Julia Evans, Dan Luu, Cloudflare, GitHub Engineering);
- technology publications;
- official RSS feeds such as OpenAI's and Google DeepMind's.

RSS sources may optionally limit how many entries are imported from unusually large historical feeds.

URL-based deduplication prevents the same feed item from being stored twice.

Semantic story deduplication happens later, when the final digest is assembled.

## Subscribers

The public product has intentionally simple subscription behavior.

```text
email
→ subscribe
→ active subscriber
→ welcome email with the latest edition
→ receives the next edition
```

There are no user accounts, passwords, dashboards, or per-user ranking profiles.

Subscribers can unsubscribe through a unique tokenized link included in each email.

Repeated subscriptions are idempotent, and a previously unsubscribed address can be reactivated by subscribing again. The welcome email is sent only when an address becomes active, not on repeat subscriptions.

`POST /subscribe` takes a JSON body with a required `email` and optional attribution strings:

```json
{
  "email": "reader@example.com",
  "acquisition_source": "linkedin",
  "acquisition_url": "https://joaoac.com/digest/2026-09-29",
  "utm_source": "linkedin",
  "utm_medium": "social",
  "utm_campaign": "launch"
}
```

`acquisition_source` is the page's `?ref=` value (for example `x`, `linkedin`, `shipclub`, `joaoac`). The frontend sends `direct` when the visit has neither `ref` nor UTM parameters (with UTMs only, the source is omitted), so a `NULL` source means the subscriber predates tracking, came through an older client, or arrived through a UTM-only campaign link.

Attribution is best-effort and never makes a valid signup fail. Non-string values are ignored, non-printable characters (control characters, line breaks, zero-width characters, non-breaking spaces, lone surrogates) are removed, values are trimmed, `acquisition_source` is lowercased, and oversized values are truncated: 64 characters for the source, 2048 for the URL, and 128 for each UTM field. Missing or empty values are stored as `NULL`.

The request body is limited to 8192 bytes; larger bodies get `413`. A worst-case payload within the field limits (254-character email, 2048-character percent-encoded URL, 64-character source and 128-character UTMs with JSON-escaped non-ASCII text) stays under that budget. The frontend truncates fields to the same limits before sending and sends only the page origin and path as `acquisition_url`.

Attribution and `created_at` (the signup date) are first-touch: they are written only when the subscriber row is created, so repeat subscriptions and reactivations keep the original values. `subscribed_at` is the latest activation time and is reset on reactivation. Rows created before `created_at` existed were backfilled from `subscribed_at`.

## Delivery

Tech Digest generates one final edition and sends it to all active subscribers through Resend.

Each recipient gets an individual message so unsubscribe links remain private.

Delivery failures are isolated per recipient and do not prevent the remaining subscriber list from receiving the edition.

An edition can open with "a note from joão": a hand-written intro to a new post on the author's blog, sent once and only after explicit approval. See [Authorial notes](docs/editorial.md).

Published editions are also available to the public site through `GET /digests` and
`GET /digests/YYYY-MM-DD`. These read the articles already marked as delivered in
SQLite, so past editions need no backfill and each new edition appears after a
successful daily send. Unsent articles are never returned by these endpoints.

`GET /digests` is paginated, 20 editions per page, newest first. The optional
`page` query parameter is a positive integer (default `1`); any other value returns
`400`, and a page past the end returns an empty list:

```json
{"editions": [{"date": "2026-10-05", "article_count": 8}], "page": 1, "has_more": true}
```

`GET /digests/YYYY-MM-DD` also returns `older_date` and `newer_date`, the adjacent
published editions (or `null`), so the site can link between editions without
loading the archive.
Right after the first successful send, the sender marks the articles delivered
(stamped with the send time, so the edition date matches the email's share links)
and calls the public site's authenticated revalidation endpoint. Publishing before
the remaining sends keeps the edition link in the email from returning `404`. Set
the same `DIGEST_REVALIDATE_TOKEN` in the API's `.env` and in the site's secrets; the optional
`DIGEST_SITE_URL` overrides the default `https://digest.joaoac.com`. Failed
revalidation is logged and retried three times without repeating email delivery.

The final email contains:

- the article title;
- source and publication date;
- compact `Why` labels;
- a direct link to the original article;
- a "Share this digest" block with links to the public edition, X and LinkedIn,
  tagged `ref=share`, `ref=x` and `ref=linkedin`.

## Configuration

Set production secrets and configuration through environment variables.

See `.env.example` and [Operations](docs/operations.md) for the current list.

Important values include:

- `TYPESAFE_API_KEY` — TypeSafe/Jev access;
- optional `TYPESAFE_MODEL` — Jev model selection;
- `RESEND_API_KEY` — email delivery;
- optional `RESEND_FROM` — sender identity;
- `PUBLIC_BASE_URL` — public URL used for unsubscribe links;
- `DIGEST_REVALIDATE_TOKEN` — shared secret for refreshing published pages;
- optional `DIGEST_SITE_URL` — public site origin for the revalidation call and the
  share links in the email (subscribers see it, so keep it on the production origin);
- optional `DIGEST_DB_PATH` — SQLite database path;
- optional job/API configuration used by the production deployment.

Never commit real secrets.

## Current Features

- RSS and Atom feed collection
- YAML-based source configuration
- configurable per-source entry limits
- SQLite persistence
- URL-based article deduplication
- daily publication-window processing
- article extraction using HTTPX and Trafilatura
- RSS excerpt fallback
- conservative metadata-only fallback
- TypeSafe Jev classification with typed `Score` outputs
- deterministic relevance scoring
- explicit editorial score floors
- configurable interest profile
- semantic story deduplication with Jev
- ranked top-5 daily digest with a featured pick
- HTML email delivery through Resend
- public subscribe/unsubscribe flow
- processing and delivery logs
- Docker-based local development
- production deployment on a VPS with Docker Compose and Cloudflare Tunnel
- consistent database backups

## Project Structure

```text
tech-digest/
├── app/
│   ├── __init__.py
│   ├── main.py
│   ├── process_daily.py
│   ├── rss.py
│   ├── db.py
│   ├── content.py
│   ├── classifier.py
│   ├── debug_classification.py
│   ├── processor.py
│   ├── scoring.py
│   ├── digest.py
│   ├── send_digest.py
│   └── email.py
│
├── config/
│   ├── sources.yaml
│   ├── interests.yaml
│   └── digest.yaml
│
├── data/
├── tests/
├── logs/
├── docs/
│   ├── architecture.md
│   ├── relevance-scoring.md
│   ├── operations.md
│   └── roadmap.md
│
├── Dockerfile
├── compose.yaml
├── compose.prod.yaml
├── requirements.txt
└── README.md
```

## Daily Lifecycle

```text
periodic collection
        ↓
SQLite metadata
        ↓
daily classification of recent articles
        ↓
deterministic ranking
        ↓
semantic deduplication
        ↓
top 8
        ↓
email delivery
```

The daily processor selects articles primarily by publication time (`published_at`), falling back to `discovered_at` when no usable publication timestamp exists.

This prevents the first import of a feed from treating historical entries as current news.

## Running Locally

Create and activate a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install dependencies:

```bash
python -m pip install -r requirements.txt
```

Load the environment variables used by the project:

```bash
set -a && source .env && set +a
```

Collect feeds:

```bash
python -m app.main
```

Classify eligible articles:

```bash
python -m app.process_daily
```

Preview the digest:

```bash
python -m app.digest
```

Debug one article without persisting a classification:

```bash
python -m app.debug_classification --url "https://example.com/article"
python -m app.debug_classification --article-id 123
```

Send the digest:

```bash
python -m app.send_digest
```

## Docker Development

Docker Compose can be used for local development and end-to-end testing.

Build and start the application:

```bash
docker compose up --build
```

One-shot pipeline commands can also be run through Compose:

```bash
docker compose run --rm digest
docker compose run --rm digest python -m app.process_daily
docker compose run --rm digest python -m app.digest
docker compose run --rm digest python -m app.send_digest
```

Use a development database path when testing destructive flows so production data is never affected.

## Production

The production deployment is designed around a single application instance with persistent SQLite storage.

The production environment is responsible for:

- exposing the subscription API;
- running scheduled collection and daily processing jobs;
- constructing the final digest;
- sending email through Resend;
- keeping the SQLite database on persistent storage.

A single-writer deployment keeps the SQLite architecture intentionally simple.

It runs on a VPS with Docker Compose behind a Cloudflare Tunnel and deploys from `master`. See [Production](docs/production.md) for deploys, configuration, backups, manual jobs and troubleshooting.

## Testing

Run the full test suite with:

```bash
python -m unittest discover -s tests -v
```

Run the full verification (format, lint, typecheck, tests) used by CI with:

```bash
python -m pip install -r requirements.txt -r requirements-dev.txt
scripts/check
```

Check whitespace errors with:

```bash
git diff --check
```

The test suite covers the main pipeline behavior, including:

- publication-window selection;
- processing retries;
- RSS excerpt fallback;
- metadata-only fallback;
- deterministic scoring;
- digest selection;
- semantic deduplication;
- subscriber lifecycle;
- delivery behavior.

## Documentation

More details:

- [Architecture](docs/architecture.md)
- [Relevance Scoring](docs/relevance-scoring.md)
- [Operations](docs/operations.md)
- [Authorial notes](docs/editorial.md)
- [Production](docs/production.md)
- [Roadmap](docs/roadmap.md)

## Status

Tech Digest is in production.

The current pipeline performs periodic collection, daily classification, deterministic ranking, semantic deduplication, final digest selection, and email delivery.

The public version is intentionally small: one editorial profile, one daily edition, and a simple subscribe/unsubscribe flow.

### Optional Brazilian Portuguese translation

Set `CF_ACCOUNT_ID` and a restricted Workers AI token in `CF_WORKERS_AI_TOKEN` in the
process environment. Keep secrets out of Git. Before enabling scheduled calls, run
`python -m app.translation` with these variables exported. It sends two fixed sample
headlines and one excerpt to Cloudflare, prints validated results and never opens the
database or sends email. Check the Portuguese wording and factual fidelity.
Each manual test uses account quota outside the scheduled limit.

Set `DIGEST_TRANSLATE=1` after verification and reload the application environment.
One non-streaming GPT-OSS 120B request covers up to five selected articles before
delivery to subscribers. Only IDs, titles and bounded RSS excerpts are submitted.
SQLite limits scheduled calls to two attempts per UTC day including failures.
This is a request limit, not an account-wide billing cap: one request stays
under about 280 neurons, against 10,000 free neurons a day. On Workers Free the
allocation is a hard limit; on Workers Paid, usage above it is billed, and every
other Workers AI call on the account shares it. Unset the flag to stop new
requests.

The optional SQLite/API fields are `title_pt_br`, `summary_pt_br` and `summary_en`.
Missing context means no summary. Existing editions are not backfilled. Errors
leave the source headline available. Curator notes and article URLs are unchanged.
