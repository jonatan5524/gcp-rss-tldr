# GCP release-notes feed: findings, parsing rules, prompt

Task 2 output. Verified 2026-12-02 against
`https://docs.cloud.google.com/feeds/gcp-release-notes.xml` (30 entries, ~850 KB).
`tests/fixtures/gcp-release-notes-sample.xml` holds 3 real days for tests.

## How it differs from the AWS feed

| | AWS What's New | GCP release notes |
|---|---|---|
| Format | RSS 2.0 | Atom |
| Entry = | one announcement | **one calendar day**, holding every product's notes |
| Date field | `published_parsed` | **no `published`**, only `updated` / `updated_parsed` (midnight US-Pacific, e.g. `2026-12-01T00:00:00-08:00`, parsed by feedparser to UTC 08:00) |
| Body | `summary` | `summary` **and** `content[0].value` (identical, HTML) |
| Link | per article | one per day: `.../release-notes#December_01_2026` |
| Size | small | 236 B to 73 KB HTML per day; median ~16k chars of text; max ~36k chars (~9k tokens) |

`handler.py`'s `published_parsed` check would silently skip every entry. Use `updated_parsed`.

### Entry body structure

```html
<h2 class="release-note-product-title">Product name</h2>
<h3>Feature|Fixed|Change|Security|Deprecated|Breaking|Announcement|Issue|...</h3>
<p>...</p>          <!-- note text; repeat h3 + body per note -->
<h2 ...>Next product</h2>
```

Seen `h3` types over 30 days: Feature 377, Security 375, Fixed 189, Change 142, Announcement 90,
Deprecated 20, Breaking 11, plus a few odd ones (language names such as Java/Python/Go,
"Libraries", release-channel names). Treat any unknown `h3` as `Other`.

119 distinct products in 30 days. **Container Optimized OS alone is 479 items** (325 of all 375
Security items are COS CVE patch lists).

## Parsing rules (decided)

1. Fetch with `feedparser`, require `entries`; use `entry.updated_parsed` (UTC, timezone-aware
   compare, not the naive `datetime.now()` the AWS handler uses).
2. Keep entries with `updated >= now_utc - 24h`. Entries are spaced exactly 24h apart (08:00 UTC),
   so a fixed daily schedule picks each day's entry exactly once. Weekends/holidays have no entry
   (expect "no news" some days). Known limitation: Google sometimes appends notes to an existing
   day's entry without changing `updated`; those late additions are missed. Accepted: no datastore.
3. Split `content[0].value` on `<h2 class="release-note-product-title">`, then on `<h3>`, into
   `(product, type, text)` items. Strip tags, unescape, collapse whitespace.
4. **Container Optimized OS filter**: keep only `Feature`, `Deprecated`, `Breaking`; drop the
   rest (CVE lists, fixes, changes). If nothing survives, COS is omitted entirely.
   (`Breaking` was added by assumption: it is rare and always actionable.)
5. Every other product keeps all types, including `Security` and `Fixed`.
6. Group items by product: **one block, and later one Telegram message, per product per day.**
7. Cap each product block at ~6,000 chars (long Apigee/Cortex bug tables); truncate with
   `[truncated]`. Whole prompt stays comfortably inside free models' context.
8. The code, not the model, attaches the link (the day's `entry.link`), so the model never has to
   copy URLs. Blocks are numbered; the model echoes `ref`.
9. Order messages: products with Breaking/Deprecated first, then the rest alphabetically. Cap
   at 30 products and ~40,000 chars of note text per day (one LLM call); anything past that
   goes into a final "+N more products: <link>" message. Normal days send everything; only a
   very heavy day (long bug tables) overflows. A product too big for the remaining budget is
   skipped so smaller ones after it can still fit; the first product is always summarized.

## Prompt

Input blocks, built by code:

```
[ref: 3]
Product: Google Kubernetes Engine
- (Feature) The c4n-standard-*-lssd and c4n-highmem-*-lssd machine types ...
- (Deprecated) ...
```

System/user prompt:

```
You are an expert Google Cloud release-notes assistant. I will provide one block per product,
containing that product's release notes from the past day, each tagged with its type (Feature,
Fixed, Change, Security, Deprecated, Breaking, Announcement, ...). Return ONLY a raw JSON array,
no markdown code fences and no text before or after it, with exactly one object per input
block, each with exactly these fields (all strings except "kinds"):
- "ref": the block's ref number, copied exactly as a string
- "service": the Google Cloud product name, as given
- "title": a short, specific headline covering the most important change for that product
- "kinds": array of the distinct note types in the block, from the input tags only
- "whats_new": 1-2 sentences on what changed, leading with the most important item
- "service_overview": one sentence describing what the product is for and who uses it, in
  general terms. It must NOT restate or paraphrase the announcement itself
- "before": what was limited or different before. Use "" if not applicable (fixes,
  security patches, announcements)
- "now": what is different now or what the reader should do. For Deprecated or Breaking
  items, state the deadline date and the required action
- "deadline": the earliest end-of-support/removal date as YYYY-MM-DD, or "" if none

Audience: cloud engineers, architects and SREs who run these services. Technical and
specific; no marketing language.

Rules:
- Base every field only on the note text provided; never guess from the product name.
- Never invent dates, versions, bug IDs or CVE numbers. Quote them exactly or omit them.
- Breaking and Deprecated items are the most important: never omit them from whats_new/now.
- Security-only blocks: say what class of issue was fixed and which component or version to
  move to; do not list CVE IDs.
- Keep each field to 1-3 sentences.
```

## Telegram message (per product, HTML parse mode)

```
<b>☁️ {service} – {title}</b>   + emoji tags from kinds: 🚀 Feature, ⚠️ Breaking,
                                 🗓️ Deprecated, 🔒 Security, 🛠️ Fixed, 🔄 Change, 📢 Announcement
🚀 <b>What's New?</b> {whats_new}
<blockquote expandable>
🏗️ <b>Service Overview:</b> {service_overview}
⏳ <b>Before:</b> {before}      <- omitted when ""
🔄 <b>Now:</b> {now}            <- omitted when ""
🗓️ <b>Deadline:</b> {deadline} <- only when set
</blockquote>
[ 🔗 Read on GCP ]  (inline button to the day's link)
```

Header message first: `☁️ GCP Daily News: N products updated` (silent, like AWS).
Keep AWS's fallbacks: invalid JSON -> plain-text send; empty list -> "no news" message.

## Open for Task 3

- Run the real prompt against the 3 fixture days with the free models
  (`google/gemma-4-31b-it:free`, fallbacks as in aws-rss-tldr) once the OpenRouter key exists;
  check JSON validity and that Breaking/Deprecated survive. Free models are rate-limited, so
  one call per day with all blocks is deliberate.
- `max_retries` on the Job plus the AWS handler's 429/5xx backoff both carry over, minus the
  Lambda-specific `get_remaining_time_in_millis` buffer (use a plain deadline, ~600s task
  timeout).
