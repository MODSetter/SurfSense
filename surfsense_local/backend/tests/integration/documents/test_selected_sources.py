"""Choosing sources by id: what chat, Studio and the agent may receive."""

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from modules.documents.models import Document, DocumentStatus, DocumentType
from modules.documents.sources import load_selected_sources
from modules.workspaces.models import Workspace
from shared.db import create_session_factory

pytestmark = pytest.mark.integration


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    """A session on the migrated database the routes use too."""
    with create_session_factory(engine)() as opened:
        yield opened


def _document(
    session: Session,
    workspace: Workspace,
    *,
    mime_type: str | None = None,
    status: DocumentStatus = DocumentStatus.READY,
) -> Document:
    document = Document(
        workspace_id=workspace.id,
        title="source",
        document_type=DocumentType.FILE if mime_type else DocumentType.NOTE,
        status=status,
        content="text",
        document_metadata=({"mime_type": mime_type} if mime_type else None),
    )
    session.add(document)
    session.flush()
    return document


def test_a_named_video_is_dropped_rather_than_refused(session: Session) -> None:
    """A video id is filtered out, not allowed to reach chat or Studio."""
    workspace = Workspace(name="Research")
    session.add(workspace)
    session.flush()
    note = _document(session, workspace)
    video = _document(session, workspace, mime_type="video/mp4")

    assert load_selected_sources(session, workspace.id, [video.id, note.id]) == [note]


def test_a_video_still_indexing_is_not_reported_as_waiting(
    session: Session,
) -> None:
    """The remaining ids keep their own not-ready rule; a video has none to meet."""
    workspace = Workspace(name="Research")
    session.add(workspace)
    session.flush()
    note = _document(session, workspace)
    video = _document(
        session, workspace, mime_type="video/webm", status=DocumentStatus.PENDING
    )

    assert load_selected_sources(session, workspace.id, [video.id, note.id]) == [note]
