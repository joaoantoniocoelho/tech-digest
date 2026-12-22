# Architecture

## Overview

Tech Digest is a small self-hosted pipeline for discovering and ranking technology articles.

Its main responsibility is not content generation.

It is a filtering system:

```text
many articles
     |
     v
personal relevance analysis
     |
     v
few links worth opening
```

It behaves like a daily personal newspaper.

Collection is cheap and runs throughout the day. The edition is chosen once, before the digest is sent: an AI editor picks from a shortlist, and TypeSafe Jev labels only what was picked. How the choice works is in [curation.md](curation.md).

## High-Level Flow

```text
Internet
   |
   | RSS / Atom, Hacker News, Lobsters, Techmeme every 4 hours
   v
Collector
   |
   v
SQLite metadata and signals
   |
   | once a day
   v
News desk: links -> stories -> shortlist
   |
   v
AI editor: finalists -> pages opened -> final order
   |
   v
TypeSafe Jev labels the finalists
   |
   v
SQLite (the plan of the day)
   |
   v
Digest Builder: limits, no repeats
   |
   v
Email
```

## Components

### Feed Collector

Implemented in:

```text
app/rss.py
app/signals.py
app/main.py
```

Responsibilities:

- fetch RSS and Atom feeds;
- read what Hacker News, Lobsters and Techmeme are pointing at, and how strongly;
- normalize basic article metadata;
- persist new URLs in SQLite;
- exit without choosing or classifying anything.

The collector exists primarily so that articles are not lost when a feed only exposes a limited number of recent entries.

Sources are configured in:

```text
config/sources.yaml
```

RSS sources may set `max_entries` to a positive integer to process only the
first entries returned by the feed; sources without it process every entry.

## Database

Implemented in:

```text
app/db.py
```

SQLite is used because the workload is small and local.

The database stores article metadata and derived classification data.

Typical article fields include:

```text
id
source
title
url
published_at
discovered_at
relevance_score
why_interesting
topics
processed_at
feed_excerpt
processing_attempts
last_processing_error
failed_at
delivered_at
signals
desk
desk_rank
```

The article URL is unique and acts as the primary deduplication mechanism.

Full article text is deliberately not stored.

`signals` is what the aggregators said about the link, `desk` and `desk_rank` are the editor's notes and order for the day's plan.

Eligibility for the daily choice uses `published_at` when it can be parsed, and `discovered_at` only as a fallback. This prevents a first import of a new RSS source from treating older feed entries as fresh news.

## Content Fetching

Implemented in:

```text
app/content.py
```

HTTPX is responsible for HTTP requests.

Trafilatura is responsible for extracting readable article content from HTML.

```text
URL
 |
 v
HTTPX
 |
 v
HTML
 |
 v
Trafilatura
 |
 v
Readable text
```

The extracted text exists only in memory during processing.

Once classification finishes, it is discarded.

The page is opened once, when the story becomes a finalist: the same read tells whether it opens for any reader, feeds the editor's second pass and feeds the classifier. If there is no text, a sufficiently long RSS excerpt is used. If both are unavailable, the classifier works from the title and URL only, with instructions to stay conservative and not infer unsupported details. That fallback text is not stored. Long articles are truncated before they are sent to the model, keeping the beginning and the end.

## Classification

Implemented in:

```text
app/classifier.py
```

The classifier uses the official `typesafe-sdk` client and one `system_one` call per article.

Each interest feature in `config/interests.yaml` becomes a typed `Score` question (levels 0–2). A separate `importance` score uses levels 0–3.

Every feature question includes the feature description, include/exclude rules, the 0/1/2 rubric, and a conservative default-to-0 instruction.

Jev returns continuous scores. Python discretizes them with explicit thresholds, not `round()`:

```text
feature strength:  < 0.75 → 0,  < 1.50 → 1,  otherwise 2
importance:        < 0.50 → 0,  < 1.50 → 1,  < 2.50 → 2,  otherwise 3
```

The model name defaults to `jev-1.13.0` and can be overridden with `TYPESAFE_MODEL`. Authentication uses `TYPESAFE_API_KEY`.

State sent to Jev contains only:

```json
{
  "title": "...",
  "content": "..."
}
```

The classifier does not produce the final relevance score.

Instead, it extracts factual feature strengths and importance. Python builds `why_interesting` from at most three **positive** features, ordered by contribution to the score, joined with ` · `. Negative features never appear in Why or topics.

Example:

```json
{
  "feature_strengths": {
    "major_ai_model_development": 2,
    "ai_agents": 1,
    "apple_ecosystem": 0
  },
  "importance": 2,
  "why_interesting": "AI models · AI agents",
  "topics": ["AI models", "AI agents"]
}
```

Feature strength values mean:

```text
0 = does not meaningfully apply (default)
1 = explicitly present, but secondary
2 = central to the article
```

Inspect a single article without writing to SQLite:

```text
python -m app.debug_classification --url "https://..."
python -m app.debug_classification --article-id 123
```

If the TypeSafe API fails, the processor retry logic records the error and may retry on a later daily run. The API key must never appear in logs.

## Relevance Scoring

Implemented in:

```text
app/scoring.py
```

The final score is calculated in Python.

This separation is intentional:

```text
Jev:
What is this article about?

Python:
How much do I care about those things?
```

This keeps personal preferences outside the model's free-form reasoning.

It also makes scoring deterministic and easier to tune.

See:

```text
docs/relevance-scoring.md
```

## Daily Processor

Implemented in:

```text
app/processor.py
app/process_daily.py
```

The daily processor plans the edition (`app/newsroom.py`) and then classifies the finalists that have no labels yet, sequentially, with the text the news desk already read. The other articles are never sent to the classifier.

Articles that cannot be classified increment `processing_attempts` and record the error. They stay in the plan: a link without labels is still worth sending.

## Digest and Delivery

Implemented in:

```text
app/digest.py
app/send_digest.py
app/email.py
app/telegram.py
```

The digest takes the plan of the day in the editor's order and applies the limits of `config/digest.yaml`: article cap, AI, essays, links per site, Hacker News and Lobsters, and no story from this edition or the last 5 days (`dedup_lookback_days`). The full list is in [curation.md](curation.md#rules-in-code). If the 06:50 job left no plan, the send job makes one first.

The HTML email mirrors the sample on digest.joaoac.com: same colors, lowercase copy, light only, numbered list with each article's source, date and Why labels on one line. The copy is in Brazilian Portuguese; topic labels are stored in English and translated when the email is rendered (`_TOPICS` in `app/email.py`, the same table as the site's `topics.ts`). The first article is the edition's pick: larger title, a "destaque do dia" label, and its title is the subject line, and the others follow in the preview text (`E mais: ...`). Scores and topic lists are hidden in the email by default (`show_score` / `show_topics` in `config/digest.yaml`).

Delivery goes through Resend (`digest.joaoac.com`). The digest is built once, then sent separately to each active subscriber with that subscriber's unsubscribe link. Articles are marked delivered when at least one send succeeds. `send_digest` does not call Telegram.

- **Retry.** A timeout, a `5xx` or the per-second limit sends that reader to the next round: 5 s, 60 s and 300 s later. An exhausted quota, an invalid address or a refused key is final. The welcome and confirmation emails retry twice, within seconds.
- **No duplicates.** Every attempt carries an `Idempotency-Key` made of the edition date and a hash of the reader's token. Resend keeps it for 24 hours, so running the job again on the same day never sends the edition twice to the same reader; a different edition for the same date is refused with `409`.
- **Inbox unsubscribe.** Editions and welcome emails carry `List-Unsubscribe` and `List-Unsubscribe-Post` (RFC 8058). The inbox POSTs to `DIGEST_API_URL/unsubscribe/<token>`: the footer link goes to the site, whose page only answers a person.

### Translated headlines

Implemented in `app/translation.py`, off unless `DIGEST_TRANSLATE=1`. The editor picks the edition; this step only rewrites the headline the reader sees. Right before the fan-out, `send_digest` makes one non-streaming call to Cloudflare Workers AI (`@cf/openai/gpt-oss-120b`, Responses API, low reasoning effort, temperature 0.2) with the id and the title of each selected article, at most five. The answer fills `title_pt_br` in `articles`, so every subscriber, the public API, the archive and the welcome email reuse the same text. The original `title` is never replaced.

- **No summaries.** The model sees titles only. Summaries from RSS excerpts were tried and left out: most feeds in an edition send no usable excerpt, and the model completed the thin ones from the title.
- **Validation.** Unknown or repeated ids discard the whole answer. A title with a link, or with markup the original does not have (`Vec<T>` copied from the title is fine), is dropped and that article stays in English. Typographic hyphens become ASCII.
- **Failure never blocks the send.** Any error, including a timeout (90 s) or missing credentials, is logged as `event=translation status=fallback` and the edition goes out with the original headlines.
- **Budget.** `translation_usage` allows two attempts per UTC day, failures included; the third is logged as `budget_exhausted`. Measured on real editions: 3 to 8 s and about 40 neurons per call, with a ceiling near 220 (3000 output tokens), against the 10,000 neurons a day that Workers AI gives for free. The cap is on requests, not on billing: on a Workers Paid account, usage above the free allocation is charged.
- **Checking it live.** `python -m app.translation` sends two fixed samples and prints the validated result; it never opens the database nor sends email.

### Authorial notes

Implemented in `app/notes.py` (validation and the editorial CLI) with storage in the `author_notes` table (`app/db.py`). A note is a title, a hand-written intro and an optional link to the blog post, with a status of `draft`, `approved` or `sent`. The workflow is in [editorial.md](editorial.md).

At send time the oldest approved note is attached to the digest, as a section after the curated list in both the HTML and the text email, unless that edition date already carried a note. It is marked `sent` with its `edition_date` right after the first successful send, together with the articles, so it is at-most-once: later runs never include it again. With no approved note the email is exactly what it was before notes existed. A note never causes a send by itself: no curated articles means no email, and the note waits.

`GET /digests/<date>` returns the edition's sent note in `note` (`null` when there is none). There is no HTTP route to create or approve notes: `python -m app.notes` writes to the database directly, so it runs on the server.

`app/telegram.py` and `app/notify.py` send operator alerts to `TELEGRAM_CHAT_ID` when the bot token is configured: collect, classification, digest send, confirmed signup, unsubscribe, and removal by bounce or complaint. Alerts are best-effort and omit full email addresses.

Subscribers live in the same SQLite database (`subscribers`). `status` is one of:

| Status | Meaning | Receives editions |
| --- | --- | --- |
| `pending` | signed up, not confirmed yet | no |
| `active` | confirmed, or subscribed before the confirmation existed | yes |
| `unsubscribed` | left by the link or the inbox button | no |
| `bounced` | permanent bounce, or on Resend's suppression list | no |
| `complained` | marked the digest as spam | no |

`POST /subscribe` makes any address that is not active `pending` and emails it a confirmation link. `GET /confirm/<token>` shows a button and `POST` activates. Only a `pending` address can be confirmed, so an old link never brings back someone who left. `POST /webhooks/resend` (`app/webhooks.py`) checks the Svix signature and moves an address to `bounced` or `complained`; temporary bounces and emails from other senders in the Resend account are ignored.

The signup request may carry optional attribution (`acquisition_source` from `?ref=`, `acquisition_url`, `utm_source`, `utm_medium`, `utm_campaign`), normalized by `normalize_attribution` in `app/subscribers.py` and stored in nullable columns of the same name. The frontend sends `acquisition_source=direct` when the visit has neither `ref` nor UTM parameters, so `NULL` means pre-tracking or a UTM-only visit. Attribution and `created_at` (the signup date) are first-touch: written only on insert, never on repeat subscriptions or reactivation. `subscribed_at` is the latest activation and is reset on reactivation; `init_db` backfills a missing `created_at` from `subscribed_at`. The JSON body limit is 8192 bytes. When an address is confirmed, a background thread sends a welcome email (`app/welcome.py`) with the latest delivered edition: the articles sharing the most recent `delivered_at`. If nothing has been delivered yet, the email says the first edition is coming. Repeat subscriptions of an active address send nothing, and a failed welcome send is logged as `welcome_send` without affecting the subscribe response. `GET /unsubscribe/<token>` only shows a confirmation page; `POST` performs the unsubscribe, so mail clients that prefetch links do not remove people.

## Docker

The production image is a long-running process: HTTP API and in-process scheduler in one container (`python -m app.server`).

Local Compose still runs one-shot jobs. The `digest` service overrides the image command to `python -m app.main`. The `api` service uses the production command.

Persistent data:

```text
local Compose (compose.yaml):           ./data:/app/data
production (compose.prod.yaml, VPS):    ./data:/data
```

Production adds a `cloudflared` container that publishes the app through a Cloudflare Tunnel, so the host exposes no port. See [production.md](production.md).

The database path is `DIGEST_DB_PATH`. It defaults to `data/digest.db`.

Compose loads `.env` and uses normal Docker networking. It does not use `network_mode: host` and does not talk to a local Ollama instance.

The editor and the translation require outbound HTTPS to `api.cloudflare.com`, and classification to `api.typesafe.ai`. Logs redact API keys, the Telegram bot token, job tokens, the Resend webhook secret, email addresses, and unsubscribe and confirmation tokens.

## Scheduling

Production does not use host cron or a second service for the pipeline. A scheduler thread inside the API process runs in `America/Sao_Paulo`:

```text
collect   every 4 hours at minute 00 (00:00, 04:00, 08:00, 12:00, 16:00, 20:00)
collect   06:45
process   06:50
send      07:00
```

A missed slot still runs if the process is up within 30 minutes for collection, or within 3 hours for processing and sending. Slots run in time order, so the 06:45 collection finishes before processing starts when both are due. A SQLite lock stops a second collect, process, or send from running at the same time. A job error is logged and does not stop the API.

Collection does not call the classifier.

Classification and digest delivery stay separate jobs, so a slow classification run cannot block feed collection. It can delay the 07:00 send until the lock is free.
