"""Revision 0037: WebRouter search, off for every existing install."""

from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import Engine, text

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


def test_a_chosen_server_is_kept_and_webrouter_stays_off(tmp_path: Path) -> None:
    """An upgrade sends no search anywhere it did not before."""
    engine = create_db_engine(tmp_path / "surfsense.db")
    command.upgrade(_config(engine), "0036")
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO web_search_settings (id, searxng_url) "
                "VALUES (1, 'https://search.firm.example')"
            )
        )

    command.upgrade(_config(engine), "0037")

    with engine.connect() as connection:
        row = connection.execute(
            text("SELECT searxng_url, webrouter FROM web_search_settings")
        ).one()
    assert tuple(row) == ("https://search.firm.example", 0)


def test_a_downgrade_drops_the_setting(tmp_path: Path) -> None:
    """Back to the server alone."""
    engine = create_db_engine(tmp_path / "surfsense.db")
    command.upgrade(_config(engine), "0037")

    command.downgrade(_config(engine), "0036")

    with engine.connect() as connection:
        columns = [
            row[1]
            for row in connection.execute(
                text("PRAGMA table_info(web_search_settings)")
            )
        ]
    assert columns == ["id", "searxng_url"]
