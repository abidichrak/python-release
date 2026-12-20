import json
from pathlib import Path

import pytest

from ingestion import app
from ingestion.config import FixturesSettings, load_settings
from ingestion.reader import FixtureError, list_fixture_files, load_records


class FakePublisher:
    def __init__(self, fail: bool = False):
        self.batches: list[tuple[str, list]] = []
        self.fail = fail

    def publish_batch(self, messages, source):
        if self.fail:
            raise RuntimeError("kafka indisponible")
        self.batches.append((source, messages))

    def close(self):
        pass


def write_json(path: Path, data) -> Path:
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


# --- reader -----------------------------------------------------------------

def test_load_records_accepts_object_and_list(tmp_path):
    assert load_records(write_json(tmp_path / "a.json", {"id": 1})) == [{"id": 1}]
    assert load_records(write_json(tmp_path / "b.json", [{"id": 1}, {"id": 2}])) == [{"id": 1}, {"id": 2}]


@pytest.mark.parametrize("content", ["{pas du json", "[1, 2]", "42", "[]"])
def test_load_records_rejects_invalid_content(tmp_path, content):
    path = tmp_path / "bad.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(FixtureError):
        load_records(path)


def test_list_fixture_files_is_sorted_and_filtered(tmp_path):
    for name in ["b.json", "a.json", "notes.txt"]:
        (tmp_path / name).write_text("{}", encoding="utf-8")
    assert [p.name for p in list_fixture_files(tmp_path)] == ["a.json", "b.json"]


def test_list_fixture_files_missing_directory(tmp_path):
    with pytest.raises(FileNotFoundError):
        list_fixture_files(tmp_path / "absent")


# --- app --------------------------------------------------------------------

def test_build_messages_uses_key_field():
    messages = app.build_messages([{"id": 7}, {"other": 1}], key_field="id")
    assert messages == [("7", {"id": 7}), (None, {"other": 1})]


def test_run_publishes_valid_files_and_reports_invalid_ones(tmp_path):
    write_json(tmp_path / "1.json", [{"id": "a"}, {"id": "b"}])
    write_json(tmp_path / "2.json", {"id": "c"})
    (tmp_path / "3.json").write_text("cassé", encoding="utf-8")
    publisher = FakePublisher()

    report = app.run(FixturesSettings(directory=tmp_path, key_field="id"), publisher)

    assert report.files_published == 2
    assert report.messages_published == 3
    assert report.files_failed == ["3.json"]
    assert publisher.batches[0] == ("1.json", [("a", {"id": "a"}), ("b", {"id": "b"})])


def test_run_archives_published_files(tmp_path):
    fixtures, processed = tmp_path / "in", tmp_path / "done"
    fixtures.mkdir()
    write_json(fixtures / "1.json", {"id": 1})

    app.run(FixturesSettings(directory=fixtures, processed_directory=processed), FakePublisher())

    assert not (fixtures / "1.json").exists()
    assert (processed / "1.json").exists()


def test_run_does_not_archive_when_publishing_fails(tmp_path):
    fixtures, processed = tmp_path / "in", tmp_path / "done"
    fixtures.mkdir()
    write_json(fixtures / "1.json", {"id": 1})

    with pytest.raises(RuntimeError):
        app.run(FixturesSettings(directory=fixtures, processed_directory=processed), FakePublisher(fail=True))

    assert (fixtures / "1.json").exists()


# --- config -----------------------------------------------------------------

def test_load_settings_with_env_overrides(tmp_path):
    config = tmp_path / "settings.toml"
    config.write_text(
        '[kafka]\nbootstrap_servers = "localhost:9092"\ntopic = "orders"\n'
        '[fixtures]\ndirectory = "fixtures"\nkey_field = ""\n',
        encoding="utf-8",
    )
    settings = load_settings(config, env={
        "KAFKA_BOOTSTRAP_SERVERS": "k1:9092, k2:9092", "LOG_LEVEL": "debug",
        "INGESTION_FIXTURES_DIR": "data", "FIXTURES_DIR": "ignored",
    })

    assert settings.kafka.bootstrap_servers == ["k1:9092", "k2:9092"]
    assert settings.kafka.topic == "orders"
    assert settings.fixtures.directory == Path("data")
    assert settings.fixtures.key_field is None
    assert settings.fixtures.processed_directory is None
    assert settings.log_level == "DEBUG"


def test_project_config_file_is_valid():
    root = Path(__file__).resolve().parents[1]
    settings = load_settings(root / "config" / "settings.toml", env={})
    assert settings.kafka.topic


# --- cli --------------------------------------------------------------------

def test_cli_fixtures_dir_overrides_config(tmp_path, caplog):
    from ingestion.__main__ import main

    caplog.set_level("INFO")
    root = Path(__file__).resolve().parents[1]
    write_json(tmp_path / "one.json", {"order_id": "X-1"})
    code = main(["--config", str(root / "config" / "settings.toml"), "--dry-run", "--fixtures-dir", str(tmp_path)])
    assert code == 0
    assert "X-1" in caplog.text
