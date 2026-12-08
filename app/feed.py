"""Fetch the GCP release-notes Atom feed and turn it into per-product blocks.

The feed has ONE entry per calendar day (stamped midnight US-Pacific, exposed by
feedparser as `updated_parsed`, there is no `published`). Each entry's HTML body
holds every product's notes: <h2 class="release-note-product-title">Product</h2>
then repeated <h3>Type</h3> + note body. See docs/feed-and-prompt.md.
"""
import html
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import feedparser

FEED_URL = "https://docs.cloud.google.com/feeds/gcp-release-notes.xml"

# Container-Optimized OS posts hundreds of CVE patch lists; only these types are worth a message.
NOISY_PRODUCT = "container optimized os"
NOISY_PRODUCT_KEEP = {"Feature", "Deprecated", "Breaking"}
PRIORITY_KINDS = {"Breaking", "Deprecated"}

MAX_PRODUCT_CHARS = 6000
MAX_PRODUCTS = 30          # same order of magnitude as aws-rss-tldr's daily volume
MAX_INPUT_CHARS = 40000    # total note text sent to the model in one call

_PRODUCT_SPLIT = re.compile(r'(?=<h2 class="release-note-product-title">)')
_PRODUCT_TITLE = re.compile(r"<h2[^>]*>(.*?)</h2>", re.S)
_KIND_SPLIT = re.compile(r"(?=<h3>)")
_KIND_TITLE = re.compile(r"<h3>(.*?)</h3>", re.S)


@dataclass
class Note:
    kind: str
    text: str


@dataclass
class Product:
    name: str
    notes: list
    link: str
    date: str  # the entry's title, e.g. "December 01, 2026"

    @property
    def kinds(self):
        return list(dict.fromkeys(n.kind for n in self.notes))

    @property
    def size(self):
        return sum(len(n.text) for n in self.notes)

    @property
    def is_priority(self):
        return any(k in PRIORITY_KINDS for k in self.kinds)


def _text(fragment: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


def _norm(name: str) -> str:
    return name.lower().replace("-", " ")


def fetch_feed(url: str = FEED_URL):
    feed = feedparser.parse(url)
    if not feed.entries:
        raise ValueError(f"No entries in feed {url} (bozo: {feed.get('bozo_exception')})")
    return feed


def recent_entries(entries, now: datetime, hours: int = 24):
    """Entries whose `updated` falls in (now - hours, now]. `now` must be tz-aware."""
    start = now - timedelta(hours=hours)
    out = []
    for e in entries:
        parsed = e.get("updated_parsed")
        if not parsed:
            continue
        when = datetime(*parsed[:6], tzinfo=timezone.utc)
        if start < when <= now:
            out.append(e)
    return out


def parse_entry(entry) -> list:
    """Split one day's entry into Products (grouped by name), applying the COS filter."""
    body = entry["content"][0]["value"] if entry.get("content") else entry.get("summary", "")
    by_name = {}
    for part in _PRODUCT_SPLIT.split(body):
        m = _PRODUCT_TITLE.match(part)
        if not m:
            continue
        name = _text(m.group(1))
        for sub in _KIND_SPLIT.split(part[m.end():]):
            k = _KIND_TITLE.match(sub)
            if not k:
                continue
            kind = _text(k.group(1)) or "Other"
            if _norm(name) == NOISY_PRODUCT and kind not in NOISY_PRODUCT_KEEP:
                continue
            text = _text(sub[k.end():])
            if text:
                by_name.setdefault(name, []).append(Note(kind, text))
    return [
        Product(name, _cap(notes), entry.get("link", ""), entry.get("title", ""))
        for name, notes in by_name.items()
    ]


def _cap(notes, limit: int = MAX_PRODUCT_CHARS):
    out, used = [], 0
    for n in notes:
        room = limit - used
        if room <= 0:
            break
        if len(n.text) > room:
            out.append(Note(n.kind, n.text[:room].rstrip() + " [truncated]"))
            break
        out.append(n)
        used += len(n.text)
    return out


def select_products(entries, now: datetime):
    """Products from the last 24h, priority (Breaking/Deprecated) first, then by name.

    Returns (shown, overflow). Products are summarized until either MAX_PRODUCTS or the
    MAX_INPUT_CHARS budget is reached; a product that does not fit the remaining budget is
    skipped (a smaller one after it may still fit). The first product is always shown.
    Overflow products are only named, so a huge day cannot blow up the single LLM call.
    """
    products = []
    for e in recent_entries(entries, now):
        products.extend(parse_entry(e))
    products.sort(key=lambda p: (not p.is_priority, p.name.casefold()))
    shown, overflow, used = [], [], 0
    for p in products:
        fits = used + p.size <= MAX_INPUT_CHARS
        if len(shown) < MAX_PRODUCTS and (fits or not shown):
            shown.append(p)
            used += p.size
        else:
            overflow.append(p)
    return shown, overflow
