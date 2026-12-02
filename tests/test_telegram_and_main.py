from datetime import datetime, timezone
from pathlib import Path

import feedparser

from app import main, telegram

FIXTURE = Path(__file__).parent / "fixtures" / "gcp-release-notes-sample.xml"
NOW = datetime(2026, 12, 1, 5, 0, tzinfo=timezone.utc)  # picks up the Nov 30 day


def test_build_message_escapes_html_and_omits_empty_fields():
    text, markup = telegram.build_message(
        {"service": "A<B", "title": "T & U", "kinds": ["Fixed", "Security"], "whats_new": "w",
         "service_overview": "o", "before": "", "now": "n", "deadline": ""}, "http://x")
    assert "A&lt;B" in text and "T &amp; U" in text
    assert "Before" not in text and "Deadline" not in text
    assert "🛠️ 🔒" in text
    assert markup["inline_keyboard"][0][0]["url"] == "http://x"


def test_build_message_shows_deadline_and_stays_under_limit():
    long = "x" * 5000
    text, _ = telegram.build_message(
        {"service": "S", "title": long, "kinds": ["Deprecated"], "whats_new": long,
         "service_overview": long, "before": long, "now": long, "deadline": "2026-12-15"}, "")
    assert "2026-12-15" in text
    assert len(text) < 4096


def test_build_message_tolerates_missing_and_bad_kinds():
    text, markup = telegram.build_message({"service": "S", "kinds": "oops"}, "")
    assert "S" in text and markup is None


def test_header_and_overflow_pluralise():
    assert "1 product updated" in telegram.build_header("Dec 1", 1)
    assert "3 products updated" in telegram.build_header("Dec 1", 3)
    assert "2 more products" in telegram.build_overflow(["A", "B"], "http://l")


class FakeSummarizer:
    def __init__(self, reply):
        self.reply, self.prompt = reply, None
        self.chat = self
        self.completions = self

    def create(self, **kw):
        self.prompt = kw["messages"][0]["content"]
        reply = self.reply
        return type("R", (), {"model": "m", "choices": [type("C", (), {"message": type(
            "M", (), {"content": reply})()})()]})()


ENV = {"PRIMARY_MODEL": "free/m:free", "FALLBACK_MODELS": "a:free,b:free"}


def run(reply, now=NOW):
    sent = []
    client = FakeSummarizer(reply)
    main.run(ENV, now=now, parsed_feed=feedparser.parse(str(FIXTURE)), client=client,
             sender=sent.extend)
    return sent, client


def test_run_sends_header_then_one_message_per_summarised_product():
    reply = '[{"ref":"1","service":"Agent Platform Workbench","title":"EOL","kinds":["Deprecated"],' \
            '"whats_new":"w","service_overview":"o","before":"","now":"n","deadline":"2026-12-15"}]'
    sent, client = run(reply)
    assert "9 products updated" in sent[0][0] and "November 30, 2026" in sent[0][0]
    assert "Agent Platform Workbench" in sent[1][0]
    assert sent[1][1]["inline_keyboard"][0][0]["url"].endswith("#November_30_2026")
    assert "[ref: 1]\nProduct: Agent Platform Workbench" in client.prompt  # priority first


def test_run_falls_back_to_plain_text_on_invalid_json():
    sent, _ = run("Sorry, cannot do JSON <b>")
    assert len(sent) == 1 and "Sorry" in sent[0][0] and "&lt;b&gt;" in sent[0][0]


def test_run_sends_no_news_message_on_empty_window():
    sent, client = run("unused", now=datetime(2026, 12, 20, tzinfo=timezone.utc))
    assert len(sent) == 1 and "No GCP release notes" in sent[0][0]
    assert client.prompt is None  # no LLM call wasted


def test_run_dry_run_prints_instead_of_sending(capsys):
    main.run({**ENV, "DRY_RUN": "1"}, now=NOW, parsed_feed=feedparser.parse(str(FIXTURE)),
             client=FakeSummarizer('[{"ref":"1","service":"S","title":"T","kinds":["Feature"],'
                                   '"whats_new":"w","service_overview":"o","now":"n"}]'))
    assert "GCP Release Notes" in capsys.readouterr().out


def test_build_message_omits_empty_now():
    text, _ = telegram.build_message({"service": "S", "title": "T", "kinds": ["Fixed"], "whats_new": "w",
                                      "service_overview": "o", "before": "", "now": ""}, "")
    assert "Now:" not in text and "Service Overview" in text


def test_run_logs_delivery_summary(caplog):
    import logging
    with caplog.at_level(logging.INFO, logger="app"):
        run('[{"ref":"1","service":"S","title":"T","kinds":["Feature"],"whats_new":"w",'
            '"service_overview":"o","now":"n"}]')
    assert any("Sent 2 messages (1 products summarized, 0 overflow)" in r.message for r in caplog.records)
