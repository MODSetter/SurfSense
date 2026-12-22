"""Let the user search through WebRouter's keyless tier when they host no SearXNG server.

Off for every existing install: nothing searches until the user turns it on.

Revision ID: 0038
Revises: 0037
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0038"
down_revision: str | Sequence[str] | None = "0037"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("web_search_settings") as table:
        table.add_column(
            sa.Column(
                "webrouter", sa.Boolean(), server_default=sa.false(), nullable=False
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("web_search_settings") as table:
        table.drop_column("webrouter")
