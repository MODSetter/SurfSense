"""Revision 0040: connection labels are unique case-insensitively again."""

from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import Engine, text
from sqlalchemy.exc import IntegrityError

from alembic import command
from shared.db import create_db_engine

pytestmark = pytest.mark.integration


def _config(engine: Engine) -> Config:
    """Alembic pointed at this engine."""
    config = Config()
    config.set_main_option(
        "script_location", str(Path(__file__).parents[2] / "alembic")
    )
    config.attributes["engine"] = engine
    return config


def _insert(engine: Engine, label: str) -> None:
    """One connection row, straight into the table."""
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO provider_connections(label, provider, base_url) "
                "VALUES (:label, 'openai_compatible', 'https://x.example')"
            ),
            {"label": label},
        )


def _labels(engine: Engine) -> list[str]:
    """Each connection's label, in insertion order."""
    with engine.connect() as connection:
        return list(
            connection.execute(
                text("SELECT label FROM provider_connections ORDER BY id")
            ).scalars()
        )


def _table_sql(engine: Engine) -> str:
    """The stored CREATE TABLE statement for `provider_connections`."""
    with engine.connect() as connection:
        return connection.execute(
            text(
                "SELECT sql FROM sqlite_master "
                "WHERE type = 'table' AND name = 'provider_connections'"
            )
        ).scalar_one()


@pytest.fixture
def at_0039(tmp_path: Path) -> Engine:
    """A database one revision short."""
    engine = create_db_engine(tmp_path / "surfsense.db")
    command.upgrade(_config(engine), "0039")
    return engine


def test_0039_allows_labels_differing_only_in_case(at_0039: Engine) -> None:
    """Reproduces the bug before 0040: the rebuilds dropped COLLATE NOCASE."""
    _insert(at_0039, "Work")
    _insert(at_0039, "work")

    assert _labels(at_0039) == ["Work", "work"]


def test_upgrading_restores_nocase_and_keeps_what_was_chosen(at_0039: Engine) -> None:
    """Rebuilding the table cascades through selections unless they are kept aside."""
    engine = at_0039
    _insert(engine, "Work")
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO selected_models"
                "(model_type, provider, connection_id, name) "
                "VALUES ('audio_gen', 'openai_compatible', 1, 'tts-1')"
            )
        )
        connection.execute(
            text(
                "INSERT INTO selected_models"
                "(model_type, provider, connection_id, name) "
                "VALUES ('text_gen', 'llamacpp', NULL, 'local-llm')"
            )
        )

    command.upgrade(_config(engine), "0040")

    assert 'COLLATE "NOCASE"' in _table_sql(engine)
    with pytest.raises(IntegrityError):
        _insert(engine, "work")
    _insert(engine, "Other")
    assert _labels(engine) == ["Work", "Other"]
    with engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT model_type, connection_id, name "
                "FROM selected_models ORDER BY model_type"
            )
        ).all()
    assert rows == [("audio_gen", 1, "tts-1"), ("text_gen", None, "local-llm")]


def test_upgrading_keeps_non_ascii_case_variants_matching_sqlite_nocase(
    at_0039: Engine,
) -> None:
    """SQLite's NOCASE folds ASCII only, so the pre-flight check matches it."""
    engine = at_0039
    _insert(engine, "Été")
    _insert(engine, "été")

    command.upgrade(_config(engine), "0040")

    assert _labels(engine) == ["Été", "été"]
    _insert(engine, "Work")
    with pytest.raises(IntegrityError):
        _insert(engine, "work")


def test_upgrading_refuses_colliding_labels_without_losing_data(
    at_0039: Engine,
) -> None:
    """Existing case-colliding rows abort loudly with nothing dropped or renamed."""
    engine = at_0039
    _insert(engine, "Work")
    _insert(engine, "work")
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO selected_models"
                "(model_type, provider, connection_id, name) "
                "VALUES ('audio_gen', 'openai_compatible', 1, 'tts-1')"
            )
        )

    with pytest.raises(RuntimeError) as raised:
        command.upgrade(_config(engine), "0040")

    message = str(raised.value)
    assert "\n" not in message
    assert "id=1 'Work', id=2 'work'" in message
    assert str(engine.url.database) in message
    assert (
        "UPDATE provider_connections SET label = '<new label>' WHERE id = <id>;"
        in message
    )
    assert "docs/architecture/data-model.md" in message
    assert _labels(engine) == ["Work", "work"]
    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT connection_id, name FROM selected_models")
        ).one() == (1, "tts-1")
        assert (
            connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one()
            == "0039"
        )
        temp_tables = connection.execute(
            text(
                "SELECT name FROM sqlite_master WHERE name LIKE '%0040%' "
                "UNION ALL SELECT name FROM sqlite_temp_master WHERE name LIKE '%0040%'"
            )
        ).all()
    assert temp_tables == []

    # Following the documented offline SQL rename lets the next startup migrate.
    with engine.begin() as connection:
        connection.execute(
            text("UPDATE provider_connections SET label = 'Work 2' WHERE id = 2")
        )
    command.upgrade(_config(engine), "0040")
    assert _labels(engine) == ["Work", "Work 2"]
    assert 'COLLATE "NOCASE"' in _table_sql(engine)
    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT connection_id, name FROM selected_models")
        ).one() == (1, "tts-1")


def test_downgrading_removes_nocase_and_keeps_what_was_chosen(at_0039: Engine) -> None:
    """Downgrading returns to 0039's table definition without dropping selections."""
    engine = at_0039
    command.upgrade(_config(engine), "0040")
    _insert(engine, "Work")
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO selected_models"
                "(model_type, provider, connection_id, name) "
                "VALUES ('audio_gen', 'openai_compatible', 1, 'tts-1')"
            )
        )

    command.downgrade(_config(engine), "0039")

    assert "NOCASE" not in _table_sql(engine)
    _insert(engine, "work")
    assert _labels(engine) == ["Work", "work"]
    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT connection_id, name FROM selected_models")
        ).one() == (1, "tts-1")
