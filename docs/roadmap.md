# Roadmap

## Current Status

The daily newspaper pipeline is functional.

Implemented:

- RSS/Atom discovery
- SQLite persistence
- deduplication
- Docker execution without a local LLM sidecar
- periodic collection from feeds, Hacker News, Lobsters and Techmeme
- links grouped into stories, weighted by outside evidence
- daily choice by an AI editor with a written guide, with a fallback by weight
- classification of the chosen links only
- HTTP article fetching
- content extraction with RSS excerpt fallback
- TypeSafe Jev classification (`typesafe-sdk`, model pin `jev-1.13.0`)
- conservative per-feature Score questions
- Python discretization of continuous Jev scores
- structured Why of at most 3 positive feature labels
- debug classification CLI
- deterministic relevance scoring
- limits per edition (AI, essays, site, Hacker News), fixed title rules, and no repeated story for 5 days
- five-link edition whose first headline is the email subject
- headlines translated to Brazilian Portuguese
- Email delivery through Resend
- confirmed signup (double opt-in), and removal of bounces and complaints

## Next: Daily Use and Calibration

Get the one edition we have right before adding others:

- read each morning's edition against what happened that day, and correct `config/editor.md`;
- add or remove sources based on what actually gets picked;
- watch `event=newsroom` for days with a fallback or many closed pages.

## Backlog

Decided on 2026-12-21, to start only when the daily edition is good:

- **Different editions.** Formats beyond the daily one (for example a weekly best-of, or a reading edition on weekends).
- **Click measurement.** Nothing measures opens or clicks per link today. It is what would tell which picks readers care about, and calibrate the editor.

Production is one container on a VPS: the HTTP API and scheduler share one SQLite file on the host's disk. Classification remains a sequential TypeSafe API call per article.

## Public Newsletter

The public digest is the same edition for every subscriber. Signup is `POST /subscribe`, confirmed by email (double opt-in), with no account or per-person preferences. Confirmed subscribers get a welcome email with the latest edition.

The public version should still avoid reproducing original article content.

The editorial unit remains:

```text
title, translated to Brazilian Portuguese
source and publication date
subjects (at most three labels)
link to original
```

The system is therefore designed as a curator rather than a republisher.

## Future Personalization

Potential improvements:

- feedback from article opens;
- explicit thumbs-up/down;
- changing feature weights over time;
- topic diversity;
- source quality signals.

These should only be added after the basic digest proves useful in daily use.

## Non-Goals

For now, Tech Digest does not need:

- Kubernetes;
- Redis;
- Celery;
- PostgreSQL;
- distributed queues;
- vector databases;
- a web frontend in this repository (the site lives in `joaoac.com/digest`);
- parallel classifier inference across articles.

The project should remain simple until actual usage creates a reason for additional infrastructure.
