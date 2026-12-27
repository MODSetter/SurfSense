"""Let a connection be Gradium's own, which does not speak OpenAI's API.

As 0035 did for ElevenLabs: SQLite cannot alter a CHECK, so the table is
rebuilt with only the check changed, and remote selections are kept aside.

Revision ID: 0039
Revises: 0038
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0039"
down_revision: str | Sequence[str] | None = "0038"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_WITHOUT = "CHECK (auth_kind IN ('api_key', 'chatgpt', 'claude_plan', 'elevenlabs'))"
_WITH = "CHECK (auth_kind IN ('api_key', 'chatgpt', 'claude_plan', 'elevenlabs', 'gradium'))"


def _rebuild(check_from: str, check_to: str) -> None:
    connection = op.get_bind()
    definition = connection.execute(
        sa.text(
            "SELECT sql FROM sqlite_master "
            "WHERE type = 'table' AND name = 'provider_connections'"
        )
    ).scalar_one()
    head = 'CREATE TABLE "provider_connections"'
    if definition.count(check_from) != 1 or not definition.startswith(head):
        raise RuntimeError("provider_connections is not the table 0039 expects")
    rebuilt = definition.replace(check_from, check_to).replace(
        head, 'CREATE TABLE "provider_connections_0039"', 1
    )

    op.execute(
        sa.text(
            "CREATE TEMP TABLE selections_0039 AS "
            "SELECT * FROM selected_models WHERE connection_id IS NOT NULL"
        )
    )
    op.execute(sa.text(rebuilt))
    op.execute(
        sa.text(
            "INSERT INTO provider_connections_0039 SELECT * FROM provider_connections"
        )
    )
    op.execute(sa.text("DROP TABLE provider_connections"))
    op.execute(
        sa.text("ALTER TABLE provider_connections_0039 RENAME TO provider_connections")
    )
    op.execute(sa.text("INSERT INTO selected_models SELECT * FROM selections_0039"))
    op.execute(sa.text("DROP TABLE selections_0039"))


def upgrade() -> None:
    _rebuild(_WITHOUT, _WITH)


def downgrade() -> None:
    # The old check cannot hold one; its selections go with it.
    op.execute(sa.text("DELETE FROM provider_connections WHERE auth_kind = 'gradium'"))
    _rebuild(_WITH, _WITHOUT)
