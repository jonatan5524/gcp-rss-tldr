"""Cloud Run Job entrypoint: feed -> OpenRouter -> Telegram. Exit non-zero on failure
so the Job's max_retries kicks in. Set DRY_RUN=1 to print instead of sending to Telegram."""
import logging
import os
import sys
from datetime import datetime, timezone

import openai

from app import feed, summarize, telegram

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
logger = logging.getLogger("app")


def run(env=os.environ, now=None, parsed_feed=None, client=None, sender=None) -> int:
    now = now or datetime.now(timezone.utc)
    dry_run = env.get("DRY_RUN") == "1"
    parsed_feed = parsed_feed or feed.fetch_feed()
    shown, overflow = feed.select_products(parsed_feed.entries, now)

    if dry_run:
        def sender(messages):  # noqa: F811
            for text, markup in messages:
                print(text, markup or "", sep="\n", end="\n\n---\n\n")
    elif sender is None:
        def sender(messages):
            telegram.send_all(env["TELEGRAM_BOT_TOKEN"], env["TELEGRAM_CHAT_ID"], messages)

    if not shown:
        logger.info("No GCP release notes in the past 24 hours")
        sender([("☁️ No GCP release notes in the past 24 hours", None)])
        logger.info("Sent the 'no news' message")
        return 0

    client = client or openai.OpenAI(base_url=summarize.OPENROUTER_BASE_URL,
                                     api_key=env["OPENROUTER_API_KEY"])
    models = [env["PRIMARY_MODEL"]] + [m for m in env.get("FALLBACK_MODELS", "").split(",") if m]
    raw = summarize.generate(client, summarize.PROMPT + "\n\nHere are the release notes:\n\n"
                             + summarize.build_input(shown), models)

    try:
        articles = summarize.parse_articles(raw, len(shown))
    except ValueError as exc:  # JSONDecodeError is a ValueError
        logger.warning("Model did not return valid JSON (%s); sending plain text", exc)
        sender([(telegram._esc(raw, 4000), None)])
        return 0
    if not articles:
        logger.warning("Model returned no usable articles; sending plain text")
        sender([(telegram._esc(raw, 4000), None)])
        return 0

    articles.sort(key=lambda a: a["ref"])
    messages = [(telegram.build_header(shown[0].date, len(shown) + len(overflow)), None)]
    for a in articles:
        messages.append(telegram.build_message(a, shown[a["ref"] - 1].link))
    if overflow:
        messages.append((telegram.build_overflow([p.name for p in overflow], shown[0].link), None))
    sender(messages)
    logger.info("Sent %d messages (%d products summarized, %d overflow)",
                len(messages), len(articles), len(overflow))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(run())
    except Exception:
        logger.exception("Run failed")
        sys.exit(1)
