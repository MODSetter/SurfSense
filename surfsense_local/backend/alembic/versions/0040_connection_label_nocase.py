"""Restore case-insensitive uniqueness on `provider_connections.label`.

`0004` created `label` with `COLLATE "NOCASE"`, matching the model, and `0007`'s
SQLite batch rebuild dropped the collation; later rebuilds copied the stored
definition verbatim. SQLite cannot alter a column's collation, so the table is
rebuilt from its stored definition with only `label` changed, keeping remote
selections aside across the drop, as `0039` did.

Revision ID: 0040
Revises: 0039
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0040"
down_revision: str | Sequence[str] | None = "0039"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_WITHOUT = "\tlabel VARCHAR NOT NULL,"
_WITH = '\tlabel VARCHAR COLLATE "NOCASE" NOT NULL,'


def _require_no_colliding_labels(connection: sa.Connection) -> None:
    # Match SQLite's NOCASE collation (ASCII case-folding only) so upgrade
    # rejects the exact rows the restored UNIQUE constraint cannot hold.
    colliding = connection.execute(
        sa.text(
            "SELECT a.id, a.label FROM provider_connections a "
            "WHERE EXISTS ("
            "SELECT 1 FROM provider_connections b "
            "WHERE b.id <> a.id "
            "AND a.label COLLATE NOCASE = b.label COLLATE NOCASE"
            ") ORDER BY a.label COLLATE NOCASE, a.id"
        )
    ).all()
    if colliding:
        rows = ", ".join(f"id={row_id} {label!r}" for row_id, label in colliding)
        db_path = connection.engine.url.database or "surfsense.db"
        if db_path == ":memory:":
            db_path = "surfsense.db"
        # Keep this one line so Electron's startup dialog (which shows the last
        # three API stderr lines) never truncates the recovery instructions.
        raise RuntimeError(
            "Cannot restore case-insensitive uniqueness on provider_connections.label "
            f"for colliding rows ({rows}). The API cannot start until they differ "
            "(restoring the pre-upgrade snapshot keeps the same collision); quit "
            f"SurfSense, open {db_path} with sqlite3 or a SQLite editor, rename all "
            "but one row per group with "
            "\"UPDATE provider_connections SET label = '<new label>' WHERE id = <id>;\" "
            "(renaming keeps selected_models intact), then start SurfSense again. "
            "See docs/architecture/data-model.md."
        )


def _rebuild(column_from: str, column_to: str) -> None:
    connection = op.get_bind()
    definition = connection.execute(
        sa.text(
            "SELECT sql FROM sqlite_master "
            "WHERE type = 'table' AND name = 'provider_connections'"
        )
    ).scalar_one()
    head = 'CREATE TABLE "provider_connections"'
    if definition.count(column_from) != 1 or not definition.startswith(head):
        raise RuntimeError("provider_connections is not the table 0040 expects")
    rebuilt = definition.replace(column_from, column_to, 1).replace(
        head, 'CREATE TABLE "provider_connections_0040"', 1
    )

    op.execute(
        sa.text(
            "CREATE TEMP TABLE selections_0040 AS "
            "SELECT * FROM selected_models WHERE connection_id IS NOT NULL"
        )
    )
    op.execute(sa.text(rebuilt))
    op.execute(
        sa.text(
            "INSERT INTO provider_connections_0040 SELECT * FROM provider_connections"
        )
    )
    op.execute(sa.text("DROP TABLE provider_connections"))
    op.execute(
        sa.text("ALTER TABLE provider_connections_0040 RENAME TO provider_connections")
    )
    op.execute(sa.text("INSERT INTO selected_models SELECT * FROM selections_0040"))
    op.execute(sa.text("DROP TABLE selections_0040"))


def upgrade() -> None:
    _require_no_colliding_labels(op.get_bind())
    _rebuild(_WITHOUT, _WITH)


def downgrade() -> None:
    _rebuild(_WITH, _WITHOUT)
