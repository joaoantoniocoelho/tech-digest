# Tech Digest

Five links a day with what happened in technology, chosen by an AI editor from what the community is actually talking about.

Tech Digest collects news from selected sources and from the places where the tech community votes (Hacker News, Lobsters, Techmeme), groups the links into stories, lets an AI editor with a written guide pick the ones worth knowing, and delivers a short edition by email every morning.

The goal is not to summarize the internet.

The goal is that the reader thinks: good thing I subscribe, or I might have missed this.

Public site: [digest.joaoac.com](https://digest.joaoac.com). On X: [@techdigestbr](https://x.com/techdigestbr).

The reader is a Brazilian who works with software. The email is free, in Brazilian Portuguese, and goes out at 7:00 AM, Brasília time.

## Goals

Tech Digest is designed to:

- collect technology articles automatically throughout the day;
- tell what mattered from outside evidence: votes, front pages, how many outlets ran a story;
- let an AI editor choose, under limits the code enforces;
- make major developments difficult to miss;
- collapse repeated coverage of the same underlying story;
- avoid republishing or permanently storing article content;
- deliver a small daily digest by email.

The final digest is intentionally lightweight.

Each link shows its headline in Brazilian Portuguese, the source, the date and up to three subjects:

```text
Migrando nossos bindings do Node para Workers
Cloudflare Blog · 21 dez · ferramentas para devs
```

The original article remains the destination.

## Principles

### AI where it helps, code where it matters

Choosing what is worth telling needs judgment, so an AI editor does it, following a guide anyone can read and change (`config/editor.md`).

What must hold every day is code: how many stories of one subject or site fit, no repeats, no page that asks the reader to pay, no link the model made up. If the editor is down, the heaviest stories go out under the same rules.

### Do not republish articles

Full article text is used temporarily while choosing and classifying and is not persisted in the database.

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

What the digest wants is written down: the editorial guide in `config/editor.md`, the sources in `config/sources.yaml` and the limits in `config/digest.yaml`. TypeSafe Jev labels each chosen link against the interests in `config/interests.yaml`; the labels tell the reader what a link is about and do not decide what goes out.

### One digest, one audience

Tech Digest sends one shared daily edition in Brazilian Portuguese, including welcome emails and plain-text alternatives. Original headlines remain available alongside optional translations. Approved author notes retain their original wording. The website serves Portuguese at the root and English under `/en`.

Subscribers do not receive individually personalized rankings.

The editorial profile belongs to the digest itself, and every active subscriber receives the same final selection.

## Architecture

```text
Feeds, Hacker News, Lobsters, Techmeme
      |
      |  every 4 hours
      v
SQLite metadata and signals
      |
      |  once a day
      v
Stories, weighted by votes and coverage
      |
      v
AI editor: finalists
      |
      v
Pages opened (HTTPX + Trafilatura)
      |
      v
AI editor: final order
      |
      v
TypeSafe Jev labels
      |
      v
Limits and repeats, in code
      |
      v
HTML email to active subscribers
```

Collection, choice, classification and delivery are separate responsibilities.

The collector stores article metadata, RSS excerpts and what the aggregators said. Article text exists only during processing and is discarded afterward.

See [Curation](docs/curation.md) for how the edition is chosen.

## Classification

Each chosen article is evaluated using TypeSafe Jev `system_one`.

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

The scores become the labels shown next to each link. See [Relevance Scoring](docs/relevance-scoring.md).

## No Repeated Stories

Links about the same event are grouped before anything is chosen, by address, by Techmeme cluster and by title. The editor also marks stories that tell the same event, and Jev compares the chosen ones with each other and with what went out in the last five days.

## Content Acquisition

The preferred path is:

```text
Article URL
→ HTTPX
→ Trafilatura
→ article text
```

If direct extraction fails, Tech Digest can use a sufficiently informative RSS excerpt.

If neither source is usable, classification falls back to its title and URL.

This keeps the pipeline resilient without requiring browser automation or storing publisher content.

## Sources

Sources are configured in `config/sources.yaml`.

The current mix includes:

- technology news (Ars Technica, The Verge, TechCrunch, The Register, Tecnoblog);
- security and investigations (BleepingComputer, Krebs on Security, 404 Media);
- first-hand announcements (OpenAI, Google DeepMind, Mistral, GitHub, languages and frameworks);
- blogs worth reading (Simon Willison, The Pragmatic Engineer, Marc Brooker).

Hacker News, Lobsters and Techmeme are read as evidence of what matters. The source shown to the reader is always the site that published the page.

RSS sources may optionally limit how many entries are imported from unusually large historical feeds.

URL-based deduplication prevents the same feed item from being stored twice.

Story deduplication happens later, when the edition is chosen.

## Subscribers

The public product has intentionally simple subscription behavior.

```text
email
→ subscribe
→ confirmation email
→ active subscriber
→ welcome email with the latest edition
→ receives the next edition
```

There are no user accounts, passwords, dashboards, or per-user ranking profiles.

Subscribers can unsubscribe through a unique tokenized link included in each email.

A signup waits for confirmation (double opt-in): `POST /subscribe` stores the address as `pending` and emails a link to `/confirm/<token>`, whose button activates it and sends the welcome email. Opening the link is not enough, because inbox scanners open links on their own. Repeated subscriptions are idempotent, an address that left can come back by subscribing and confirming again, and each address gets at most three confirmation emails a day. The answer is always the same, so the form never reveals who is subscribed.

Addresses that bounce for good or mark the digest as spam leave the list on their own through the Resend webhook ([production.md](docs/production.md#resend-webhook)).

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

Delivery failures are isolated per recipient and do not prevent the remaining subscriber list from receiving the edition. Failures that may pass on their own (timeout, `5xx`, rate limit) are tried again in up to three more rounds, with an idempotency key so nobody gets the edition twice.

An edition can close with "uma nota do joão": a hand-written intro to a new post on the author's blog, sent once and only after explicit approval. See [Authorial notes](docs/editorial.md).

Published editions are also available to the public site through `GET /digests` and
`GET /digests/YYYY-MM-DD`. These read the articles already marked as delivered in
SQLite, so past editions need no backfill and each new edition appears after a
successful daily send. Unsent articles are never returned by these endpoints.

`GET /digests` is paginated, 20 editions per page, newest first. The optional
`page` query parameter is a positive integer (default `1`); any other value returns
`400`, and a page past the end returns an empty list:

```json
{"editions": [{"date": "2026-10-05", "article_count": 5, "title": "Top story"}], "page": 1, "has_more": true}
```

`title` is the edition's lead; `title_pt_br` comes along when that title was translated.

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

- the first story as "destaque do dia", whose headline is also the subject line;
- the other links, each with source, publication date and subjects;
- the author's note, when there is one;
- a "compartilhe esta edição" block with links to the public edition, X and LinkedIn,
  tagged `ref=share`, `ref=x` and `ref=linkedin`;
- a footer with the site, past editions, the digest's X profile and the unsubscribe link.

## Configuration

Set production secrets and configuration through environment variables.

See `.env.example` and [Operations](docs/operations.md) for the current list.

Important values include:

- `TYPESAFE_API_KEY` — TypeSafe/Jev access;
- optional `TYPESAFE_MODEL` — Jev model selection;
- `CF_ACCOUNT_ID` and `CF_WORKERS_AI_TOKEN` — the AI editor and headline translation (without them the edition is chosen by weight alone);
- `RESEND_API_KEY` — email delivery;
- optional `RESEND_FROM` — sender identity;
- `PUBLIC_BASE_URL` — public URL used for unsubscribe links;
- optional `DIGEST_API_URL` — this API as readers reach it, for confirmation links and the
  inbox unsubscribe button (defaults to `https://api.digest.joaoac.com`);
- optional `RESEND_WEBHOOK_SECRET` — turns on the bounce and complaint webhook;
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
- Hacker News, Lobsters and Techmeme read as signals
- links grouped into stories and weighted by outside evidence
- daily choice by an AI editor, in two passes, with a written guide
- fallback edition when the editor is unavailable
- limits per subject, kind and site; no repeated story for five days
- article extraction using HTTPX and Trafilatura
- TypeSafe Jev labels with typed `Score` outputs
- HTML email delivery through Resend
- public subscribe/unsubscribe flow with email confirmation
- one-click unsubscribe in the inbox, and automatic removal of bounces and complaints
- processing and delivery logs
- Docker-based local development
- production deployment on a VPS with Docker Compose and Cloudflare Tunnel
- consistent database backups

## Project Structure

```text
tech-digest/
├── app/
│   ├── server.py, scheduler.py, pipeline.py       the running service: API and daily jobs
│   ├── main.py, rss.py, signals.py                collection
│   ├── desk.py, newsroom.py, editor.py            stories, shortlist and the AI editor
│   ├── content.py, filters.py, links.py           pages, title rules and addresses
│   ├── process_daily.py, processor.py             the daily choice and its labels
│   ├── classifier.py, scoring.py                  TypeSafe Jev and the score
│   ├── translation.py, workers_ai.py              headline translation
│   ├── digest.py, email.py, share.py              the edition, its email and share links
│   ├── send_digest.py, publication.py             delivery and the site refresh
│   ├── subscribers.py, welcome.py, webhooks.py    signup, welcome email, bounces
│   ├── notes.py                                   authorial notes
│   ├── notify.py, telegram.py, log.py             operator alerts and logs
│   ├── backup.py, debug_classification.py         tools
│   └── db.py                                      SQLite schema and queries
│
├── config/
│   ├── editor.md
│   ├── sources.yaml
│   ├── interests.yaml
│   └── digest.yaml
│
├── data/
├── docs/                 see Documentation below
├── scripts/              check, deploy, prod
├── tests/
├── typings/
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
SQLite metadata and signals
        ↓
stories and shortlist
        ↓
AI editor
        ↓
labels for the finalists
        ↓
limits, five links
        ↓
email delivery
```

News is dated by publication time (`published_at`), falling back to `discovered_at` when no usable publication timestamp exists. This prevents the first import of a feed from treating historical entries as current news. A link that keeps gaining votes stays eligible for up to four days.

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

Choose the edition and label it:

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
- what the aggregators say and how it is merged;
- grouping links into stories and weighing them;
- the editor's answers, good and bad, and the fallback without it;
- limits and deduplication;
- metadata-only fallback;
- deterministic scoring;
- subscriber lifecycle;
- delivery behavior.

## Documentation

About the product, in Portuguese (read these before writing any text or making any piece):

- [Marca, público e voz](docs/brand.md): what it is, goal, audience, language, voice, visual identity
- [Como produzir conteúdo](docs/content.md): where facts come from, recipes per channel, links, checklist
- [Editorial guide](config/editor.md): what gets into an edition

About the system:

- [Architecture](docs/architecture.md)
- [Curation](docs/curation.md)
- [Relevance Scoring](docs/relevance-scoring.md)
- [Operations](docs/operations.md)
- [Authorial notes](docs/editorial.md)
- [Production](docs/production.md)
- [Roadmap](docs/roadmap.md)

## Status

Tech Digest is in production.

The current pipeline performs periodic collection, a daily choice by an AI editor, classification of the chosen links, and email delivery.

The public version is intentionally small: one editorial profile, one daily edition, and a simple subscribe/unsubscribe flow.

### Optional Brazilian Portuguese translation

Set `CF_ACCOUNT_ID` and a restricted Workers AI token in `CF_WORKERS_AI_TOKEN` in the
process environment. Keep secrets out of Git. Before enabling scheduled calls, run
`python -m app.translation` with these variables exported. It sends two fixed sample
headlines to Cloudflare, prints validated results and never opens the
database or sends email. Check the Portuguese wording and fidelity.
Each manual test uses account quota outside the scheduled limit.

Set `DIGEST_TRANSLATE=1` after verification and reload the application environment.
One non-streaming GPT-OSS 120B request covers up to five selected articles before
delivery to subscribers. Only IDs and titles are submitted; there are no summaries.
SQLite limits scheduled calls to two attempts per UTC day including failures.
This is a request limit, not an account-wide billing cap: one request stays
under about 220 neurons, against 10,000 free neurons a day. On Workers Free the
allocation is a hard limit; on Workers Paid, usage above it is billed, and every
other Workers AI call on the account shares it. Unset the flag to stop new
requests.

The optional SQLite/API field is `title_pt_br`. Existing editions are not
backfilled. Errors leave the source headline available. Curator notes and article URLs are unchanged.
