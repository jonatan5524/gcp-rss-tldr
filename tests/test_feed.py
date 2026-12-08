from datetime import datetime, timezone
from pathlib import Path

import feedparser

from app import feed

FIXTURE = Path(__file__).parent / "fixtures" / "gcp-release-notes-sample.xml"
parsed = feedparser.parse(str(FIXTURE))
ENTRIES = parsed.entries  # Dec 01 (tiny), Nov 30 (18 items), Nov 25 (COS-heavy)


def utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


def test_fixture_has_three_days():
    assert [e.title for e in ENTRIES] == ["December 01, 2026", "November 30, 2026", "November 25, 2026"]


def test_recent_entries_window_is_exactly_once():
    # entries are stamped 08:00 UTC; a 05:00 UTC run the next day sees exactly the previous day
    got = feed.recent_entries(ENTRIES, utc(2026, 12, 2, 5, 0))
    assert [e.title for e in got] == ["December 01, 2026"]
    got = feed.recent_entries(ENTRIES, utc(2026, 12, 1, 5, 0))
    assert [e.title for e in got] == ["November 30, 2026"]


def test_recent_entries_ignores_entries_without_updated():
    assert feed.recent_entries([{"title": "x"}], utc(2026, 12, 2)) == []


def test_parse_entry_groups_by_product_with_kinds():
    nov30 = ENTRIES[1]
    products = {p.name: p for p in feed.parse_entry(nov30)}
    wb = products["Agent Platform Workbench"]
    assert wb.kinds == ["Deprecated", "Feature"]
    assert wb.is_priority
    assert len(wb.notes) == 5  # 4 deprecations + 1 feature collapsed into one product
    assert wb.link.endswith("#November_30_2026")
    assert not products["Filestore"].is_priority


def test_cos_keeps_only_features_deprecations_breaking():
    products = feed.parse_entry(ENTRIES[2])
    cos = [p for p in products if p.name == "Container Optimized OS"]
    for p in cos:
        assert set(p.kinds) <= feed.NOISY_PRODUCT_KEEP
    raw = ENTRIES[2]["content"][0]["value"]
    assert raw.count("<h3>Security</h3>") > 10  # the fixture really is noisy
    assert not any("Security" in p.kinds for p in cos)


def test_other_products_keep_security():
    products = feed.parse_entry(ENTRIES[1])
    assert any("Security" in p.kinds for p in products if p.name != "Container Optimized OS")


def test_select_products_orders_priority_first_and_caps():
    shown, overflow = feed.select_products(ENTRIES, utc(2026, 12, 1, 5, 0))  # Nov 30 day
    assert len(shown) + len(overflow) == 9
    assert len(shown) <= feed.MAX_PRODUCTS
    flags = [p.is_priority for p in shown]
    assert flags == sorted(flags, reverse=True)  # all priority products before the rest


def test_cap_truncates_long_products():
    notes = [feed.Note("Fixed", "x" * 5000), feed.Note("Fixed", "y" * 5000), feed.Note("Fixed", "z")]
    capped = feed._cap(notes, 6000)
    assert sum(len(n.text) for n in capped) <= 6000 + len(" [truncated]")
    assert capped[-1].text.endswith("[truncated]")
    assert len(capped) == 2


def test_empty_window_returns_nothing():
    assert feed.select_products(ENTRIES, utc(2026, 12, 20)) == ([], [])


def test_overflow_when_more_products_than_cap(monkeypatch):
    monkeypatch.setattr(feed, "MAX_PRODUCTS", 4)
    shown, overflow = feed.select_products(ENTRIES, utc(2026, 12, 1, 5, 0))
    assert len(shown) == 4 and len(overflow) == 5
    assert shown[0].name == "Agent Platform Workbench"  # the Deprecated one survives the cap


def _fake_day(monkeypatch, sizes):
    products = [feed.Product(f"P{i:02d}", [feed.Note("Feature", "x" * n)], "", "")
                for i, n in enumerate(sizes)]
    monkeypatch.setattr(feed, "recent_entries", lambda entries, now: [None])
    monkeypatch.setattr(feed, "parse_entry", lambda e: list(products))


def test_char_budget_skips_big_product_but_keeps_smaller_ones(monkeypatch):
    _fake_day(monkeypatch, [100, 5000, 100, 100])
    monkeypatch.setattr(feed, "MAX_INPUT_CHARS", 1000)
    shown, overflow = feed.select_products([], utc(2026, 12, 1))
    assert [p.name for p in shown] == ["P00", "P02", "P03"]
    assert [p.name for p in overflow] == ["P01"]


def test_char_budget_always_shows_first_product(monkeypatch):
    _fake_day(monkeypatch, [5000, 100])
    monkeypatch.setattr(feed, "MAX_INPUT_CHARS", 1000)
    shown, overflow = feed.select_products([], utc(2026, 12, 1))
    assert [p.name for p in shown] == ["P00"]
    assert [p.name for p in overflow] == ["P01"]


def test_default_limits_fit_a_normal_day():
    shown, overflow = feed.select_products(ENTRIES, utc(2026, 12, 1, 5, 0))
    assert len(shown) == 9 and overflow == []
