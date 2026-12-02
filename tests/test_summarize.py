import pytest

from app import summarize
from app.feed import Note, Product


class HttpError(Exception):
    def __init__(self, status):
        self.status_code = status


class FakeClient:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0
        self.chat = self
        self.completions = self

    def create(self, **kw):
        self.calls += 1
        out = self.outcomes.pop(0)
        if isinstance(out, Exception):
            raise out

        class R:
            model = "m"
            choices = [type("C", (), {"message": type("M", (), {"content": out})()})()]
        return R()


def products():
    return [Product("BigQuery", [Note("Feature", "a"), Note("Fixed", "b")], "l1", "d"),
            Product("Filestore", [Note("Change", "c")], "l2", "d")]


def test_build_input_numbers_blocks_and_tags_notes():
    text = summarize.build_input(products())
    assert "[ref: 1]\nProduct: BigQuery\n- (Feature) a\n- (Fixed) b" in text
    assert "[ref: 2]\nProduct: Filestore" in text


def test_parse_articles_strips_fences_and_normalises_ref():
    raw = '```json\n[{"ref": "2", "service": "Filestore"}, {"ref": 1}]\n```'
    got = summarize.parse_articles(raw, 2)
    assert [a["ref"] for a in got] == [2, 1]


def test_parse_articles_drops_unknown_or_bad_refs():
    raw = '[{"ref": "9"}, {"ref": "x"}, {"nope": 1}, {"ref": "1"}]'
    assert [a["ref"] for a in summarize.parse_articles(raw, 2)] == [1]


def test_parse_articles_rejects_non_array_and_garbage():
    with pytest.raises(ValueError):
        summarize.parse_articles('{"a": 1}', 2)
    with pytest.raises(ValueError):
        summarize.parse_articles("sorry, here is a summary", 2)


def test_generate_retries_transient_then_succeeds():
    c = FakeClient([HttpError(429), HttpError(503), "ok"])
    assert summarize.generate(c, "p", ["m1", "m2"], sleep=lambda s: None) == "ok"
    assert c.calls == 3


def test_generate_does_not_retry_client_errors():
    c = FakeClient([HttpError(401), "ok"])
    with pytest.raises(HttpError):
        summarize.generate(c, "p", ["m1"], sleep=lambda s: None)
    assert c.calls == 1


def test_generate_gives_up_after_max_attempts():
    c = FakeClient([HttpError(429)] * summarize.MAX_ATTEMPTS)
    with pytest.raises(HttpError):
        summarize.generate(c, "p", ["m1"], sleep=lambda s: None)
    assert c.calls == summarize.MAX_ATTEMPTS


def test_generate_respects_deadline():
    ticks = iter([0, 1000, 1000, 1000])
    c = FakeClient([HttpError(503), "ok"])
    with pytest.raises(HttpError):
        summarize.generate(c, "p", ["m1"], sleep=lambda s: None, clock=lambda: next(ticks))
    assert c.calls == 1
