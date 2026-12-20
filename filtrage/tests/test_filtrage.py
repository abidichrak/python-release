import json
from pathlib import Path

import pytest

from filtrage import app
from filtrage.config import load_settings
from filtrage.consumer import IncomingMessage
from filtrage.filters import Deduplicator, RecordFilter, Rule, get_field, project
from filtrage.sink import JsonlSink

ORDER = {"order_id": "A-1", "status": "paid", "amount": 50, "currency": "EUR", "customer": {"id": "C-1"}}


def read_jsonl(path: Path) -> list:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


# --- filters ----------------------------------------------------------------

def test_get_field_handles_nested_and_missing():
    from filtrage.filters import MISSING

    assert get_field(ORDER, "customer.id") == "C-1"
    assert get_field(ORDER, "customer.name") is MISSING
    assert get_field(ORDER, "amount.value") is MISSING


@pytest.mark.parametrize(
    ("rule", "expected_ok"),
    [
        (Rule("amount", "gte", 50), True),
        (Rule("amount", "gt", 50), False),
        (Rule("status", "in", ["paid", "shipped"]), True),
        (Rule("status", "not_in", ["paid"]), False),
        (Rule("currency", "eq", "EUR"), True),
        (Rule("currency", "gt", 3), False),  # type incompatible -> rejet, pas d'exception
        (Rule("absent", "eq", 1), False),
        (Rule("order_id", "contains", "A-"), True),
        (Rule("order_id", "contains", "Z"), False),
        (Rule("amount", "contains", 5), False),  # type incompatible
    ],
)
def test_rule_violation(rule, expected_ok):
    assert (rule.violation(ORDER) is None) is expected_ok


def test_unknown_operator_is_refused():
    with pytest.raises(ValueError):
        Rule("amount", "between", [1, 2])


def test_record_filter_collects_all_reasons():
    record_filter = RecordFilter(["order_id", "customer.id"], [Rule("amount", "gte", 100), Rule("order_id", "ne", "x")])
    reasons = record_filter.evaluate({"amount": 5, "customer": {}})
    assert reasons == [
        "champ obligatoire manquant : order_id",
        "champ obligatoire manquant : customer.id",
        "amount=5 ne respecte pas 'gte 100'",
    ]
    assert record_filter.evaluate({**ORDER, "amount": 100}) == []


def test_required_field_must_not_be_blank():
    record_filter = RecordFilter(["order_id", "amount"])
    assert record_filter.evaluate({"order_id": "  ", "amount": 0}) == ["champ obligatoire manquant : order_id"]


def test_deduplicator_is_bounded():
    dedup = Deduplicator("id", max_size=2)
    for i in (1, 2, 3):
        dedup.remember({"id": i})
    assert not dedup.is_duplicate({"id": 1})  # évincé
    assert dedup.is_duplicate({"id": 3})
    assert not dedup.is_duplicate({"other": 1})


def test_project():
    assert project(ORDER, ["order_id", "amount", "unknown"]) == {"order_id": "A-1", "amount": 50}
    assert project(ORDER, []) is ORDER


# --- processor & loop -------------------------------------------------------

@pytest.fixture
def processor(tmp_path):
    proc = app.MessageProcessor(
        RecordFilter(["order_id"], [Rule("amount", "gte", 10)]),
        JsonlSink(tmp_path / "accepted.jsonl"),
        JsonlSink(tmp_path / "rejected.jsonl"),
        Deduplicator("order_id"),
        keep_fields=["order_id", "amount"],
    )
    yield proc
    proc.accepted.close()
    proc.rejected.close()


def msg(value, offset=0) -> IncomingMessage:
    raw = value if isinstance(value, bytes) else json.dumps(value).encode()
    return IncomingMessage(value=raw, topic="orders", offset=offset)


def test_processor_routes_messages(processor, tmp_path):
    messages = [
        msg(ORDER, 0),
        msg({**ORDER, "order_id": "A-2", "amount": 3}, 1),
        msg(ORDER, 2),            # doublon
        msg(b"{cass\xc3\xa9", 3),  # JSON invalide
        msg([1, 2], 4),           # pas un objet
    ]
    results = [processor.process(m) for m in messages]
    processor.flush()

    assert results == [True, False, False, False, False]
    assert processor.stats == app.Stats(received=5, accepted=1, rejected=4)
    assert read_jsonl(tmp_path / "accepted.jsonl") == [{"order_id": "A-1", "amount": 50}]
    rejected = read_jsonl(tmp_path / "rejected.jsonl")
    assert rejected[1]["reasons"] == ["doublon sur order_id"]
    assert rejected[2]["source"] == {"topic": "orders", "partition": 0, "offset": 3}


def test_rejected_record_is_not_remembered_for_dedup(processor):
    assert not processor.process(msg({**ORDER, "amount": 1}))
    assert processor.process(msg(ORDER))  # même id, corrigé -> accepté


class FakeSource:
    def __init__(self, batches):
        self.batches = list(batches)
        self.commits = 0

    def poll(self, timeout_ms):
        return self.batches.pop(0) if self.batches else []

    def commit(self):
        self.commits += 1

    def close(self):
        pass


def test_run_commits_each_batch_and_stops_when_idle(processor):
    source = FakeSource([[msg(ORDER)], [], [msg({**ORDER, "order_id": "A-9"})]])
    stats = app.run(source, processor, poll_timeout_ms=0, idle_timeout_seconds=0.05)
    assert stats.accepted == 2
    assert source.commits == 2


def test_run_honours_stop_signal(processor):
    source = FakeSource([[msg(ORDER)]])
    stats = app.run(source, processor, should_stop=lambda: True)
    assert stats.received == 0


# --- config -----------------------------------------------------------------

def test_project_config_file_is_valid():
    root = Path(__file__).resolve().parents[1]
    settings = load_settings(root / "config" / "settings.toml", env={"OUTPUT_DIR": "/data", "KAFKA_TOPIC": "t2"})
    assert settings.kafka.topic == "t2"
    assert settings.output.accepted_path == Path("/data/accepted.jsonl")
    assert all(isinstance(rule, Rule) for rule in settings.filters.rules)
    assert settings.filters.deduplicate_on == "order_id"
