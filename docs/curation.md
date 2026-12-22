# Curation

How the five links of the day are chosen. Labels under each link are a separate step, in [relevance-scoring.md](relevance-scoring.md).

The promise: someone who opens the email at 7:00 knows what happened in technology, and finds at least one thing they would have missed.

## The path of a link

```text
feeds + Hacker News + Lobsters + Techmeme     collect, every 4 hours (app/main.py)
        |
        v
stories: every link about one event, together (app/desk.py)
        |      weight = votes, front page, outlets, source
        v
shortlist of 60 stories
        |
        v
editor, first pass: 12 finalists from headlines   (app/editor.py, config/editor.md)
        |
        v
each finalist's page is opened                    (app/newsroom.py)
        |      paywall, login, empty page or another language: next link of the story
        v
editor, second pass: order after reading the openings
        |
        v
limits and repeats, enforced in code              (app/digest.py, config/digest.yaml)
        |
        v
five links; the first names the email
```

## Votes are evidence, not sources

Hacker News, Lobsters and Techmeme tell what people are talking about. They are never the source shown to the reader: each link keeps the site that published it, and `articles.signals` stores what the aggregator said (`hn_points`, `hn_comments`, `lobsters_score`, `techmeme_position`, `techmeme_coverage`). Signals are merged each time a link is seen again, so a story that grows during the day gains weight.

`story_weight` adds these up on a logarithmic scale, plus the number of outlets that ran the story and the `weight` of its source in `config/sources.yaml`. It never looks at the subject.

## The editor

`config/editor.md` is the editorial guide, in Portuguese: who the reader is, what goes in, what stays out, how to order. **To change what the digest picks, edit that file first.** Code around it only holds what must never depend on a model's mood.

The model is `@cf/openai/gpt-oss-120b` on Cloudflare Workers AI, the same account and variables as the translation (`CF_ACCOUNT_ID`, `CF_WORKERS_AI_TOKEN`). It receives headlines, public excerpts and the opening of the finalists' pages, and answers with numbers from the list. It cannot add a link or rewrite a title, and what the pages say is treated as data, never as instructions.

When it fails:

- first pass down: the heaviest stories go out in order of weight, under the same limits (`event=editor status=fallback`);
- second pass down: the first pass order stands (`status=first_pass`).

## Rules in code

| Rule | Where | Why |
| --- | --- | --- |
| At most 2 stories found only on Hacker News, 3 in the worst case; at most 14 on the shortlist | `edition`, `desk` in `config/digest.yaml` | It publishes more than everyone else together and used to fill whole editions |
| At most 2 AI stories, and never more than 3 | `max_ai`, `ai_hard_limit` | Same reason; the third needs to be unmissable, or better than a weak story on another subject |
| At most 2 security stories | `max_security` | Breaches come every day |
| At most 2 articles or essays | `max_reads` | The digest is news first |
| At most 2 links per site | `max_per_source` | |
| One link per story; nothing that went out in the last 5 days | `group_stories`, `dedup_lookback_days`, and a last check by Jev on the chosen ones | |
| The first link is a news item and not a question, when there is one | `select_edition` | Its title is the subject of the email |
| Every link opens for any reader, in English or Portuguese | `is_open`, `unreadable_domains` | |
| No job posts, profanity or resurfaced posts with a past year | `title_filters` | |

The final order is the editor's grade (0 to 10) plus up to 5 points for the size of the story (`WEIGHT_IN_ORDER` in `app/editor.py`), so the biggest news of the day does not lose its place to a taste for the obscure. Below `minimum_score` a story is weak.

A pick over a limit is skipped. It comes back when the good stories run out, before any weak one; the hard limits hold until the end.

When the chosen link is titled with little more than a product name, the story goes out through a known site whose title tells the news.

## Where to look when an edition is bad

The plan of the day stays in the database: `articles.desk` has the editor's kind, grade and reason for each finalist and `desk_rank` its place. `python -m app.digest` prints the edition planned for today. The log lines are `event=newsroom` (how many stories, picks, closed pages, and whether the editor worked) and `event=collect_signals` (one per aggregator).

## Cost

Two calls a day, measured on real days and counted with the translation: see [production.md](production.md#cloudflare-workers-ai). The scheduler runs each job once and does not retry; the send job plans the edition itself only when the 06:50 job left no plan.
