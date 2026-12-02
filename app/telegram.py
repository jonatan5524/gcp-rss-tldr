"""Build and send Telegram messages (HTML parse mode)."""
import html
import logging
import time

import requests

logger = logging.getLogger(__name__)

KIND_EMOJI = {
    "Feature": "🚀", "Breaking": "⚠️", "Deprecated": "🗓️", "Security": "🔒",
    "Fixed": "🛠️", "Change": "🔄", "Announcement": "📢", "Issue": "🐞",
}
FIELD_LIMITS = {"title": 150, "whats_new": 700, "service_overview": 400,
                "before": 500, "now": 700}


def _esc(value, limit=None) -> str:
    text = str(value or "").strip()
    if limit and len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return html.escape(text, quote=False)


def build_message(article: dict, link: str):
    """(text, reply_markup) for one product. Before/Deadline are omitted when empty."""
    kinds = article.get("kinds") if isinstance(article.get("kinds"), list) else []
    tags = " ".join(KIND_EMOJI.get(k, "📝") for k in dict.fromkeys(kinds))
    f = {k: _esc(article.get(k), lim) for k, lim in FIELD_LIMITS.items()}
    service = _esc(article.get("service"), 80)

    detail = [f"🏗️ <b>Service Overview:</b> {f['service_overview']}"]
    if f["before"]:
        detail.append(f"⏳ <b>Before:</b> {f['before']}")
    if f["now"]:
        detail.append(f"🔄 <b>Now:</b> {f['now']}")
    if _esc(article.get("deadline"), 20):
        detail.append(f"🗓️ <b>Deadline:</b> {_esc(article.get('deadline'), 20)}")

    text = (
        f"<b>☁️ {service} – {f['title']}</b> {tags}\n\n"
        f"🚀 <b>What's New?</b> {f['whats_new']}\n\n"
        f"<blockquote expandable>" + "\n\n".join(detail) + "</blockquote>"
    )
    markup = {"inline_keyboard": [[{"text": "🔗 Read on GCP", "url": link}]]} if link else None
    return text, markup


def build_header(date: str, count: int) -> str:
    return f"☁️ <b>GCP Release Notes — {_esc(date)}</b>: {count} product{'s' if count != 1 else ''} updated"


def build_overflow(names: list, link: str) -> str:
    shown = ", ".join(_esc(n) for n in names[:20])
    more = f" (+{len(names) - 20} more)" if len(names) > 20 else ""
    return f"➕ <b>{len(names)} more products updated:</b> {shown}{more}\n{_esc(link)}"


def send_all(token: str, chat_id: str, messages: list, pause: float = 1.0, sleep=time.sleep):
    """messages: list of (text, reply_markup|None). Raises on any Telegram failure."""
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    for i, (text, markup) in enumerate(messages):
        payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                   "disable_web_page_preview": True, "disable_notification": True}
        if markup:
            payload["reply_markup"] = markup
        resp = requests.post(url, json=payload, timeout=30)
        if resp.status_code == 429:
            wait = resp.json().get("parameters", {}).get("retry_after", 5)
            sleep(min(wait, 30))
            resp = requests.post(url, json=payload, timeout=30)
        if resp.status_code != 200:
            # never log the URL: it contains the bot token
            raise RuntimeError(f"Telegram API error {resp.status_code}: {resp.text}")
        if i < len(messages) - 1:
            sleep(pause)
