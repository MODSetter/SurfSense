"""Revision 0039: a connection can be Gradium's own."""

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


def _insert(engine: Engine, label: str, auth_kind: str) -> None:
    """One connection row, straight into the table."""
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO provider_connections"
                "(label, provider, base_url, auth_kind) "
                "VALUES (:label, 'openai_compatible', 'https://x.example', :kind)"
            ),
            {"label": label, "kind": auth_kind},
        )


def _kinds(engine: Engine) -> list[str]:
    """Each connection's `auth_kind`, by label."""
    with engine.connect() as connection:
        return [
            row[0]
            for row in connection.execute(
                text("SELECT auth_kind FROM provider_connections ORDER BY label")
            )
        ]


@pytest.fixture
def at_0038(tmp_path: Path) -> Engine:
    """A database one revision short."""
    engine = create_db_engine(tmp_path / "surfsense.db")
    command.upgrade(_config(engine), "0038")
    return engine


def test_upgrading_takes_gradium_and_keeps_what_was_chosen(at_0038: Engine) -> None:
    """Rebuilding the table cascades through selections unless they are kept aside."""
    engine = at_0038
    _insert(engine, "server", "api_key")
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO selected_models"
                "(model_type, provider, connection_id, name) "
                "VALUES ('audio_gen', 'openai_compatible', 1, 'tts-1')"
            )
        )
    with pytest.raises(IntegrityError):
        _insert(engine, "too early", "gradium")

    command.upgrade(_config(engine), "0039")

    _insert(engine, "voices", "gradium")
    assert _kinds(engine) == ["api_key", "gradium"]
    with engine.connect() as connection:
        assert connection.execute(
            text("SELECT connection_id, name FROM selected_models")
        ).one() == (1, "tts-1")


def test_downgrading_takes_gradium_connections_with_it(at_0038: Engine) -> None:
    """The old check cannot hold one, and the rest stay."""
    engine = at_0038
    command.upgrade(_config(engine), "0039")
    _insert(engine, "server", "api_key")
    _insert(engine, "voices", "gradium")

    command.downgrade(_config(engine), "0038")

    assert _kinds(engine) == ["api_key"]
