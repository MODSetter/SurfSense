"""A render, saved page or saved Markdown document without artifact_id titled like one its thread already made, in the same format, is refused.

Weaker models left artifact_id out of edits, so a change became a second
document (Gemma 4 31B in 5 of 18 ladder runs, 08-model-ladder-results). Another
format under the same title is a new document ("now a PDF version").
"""

import threading
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import select
from sqlalchemy.orm import Session

from modules.agent.tool_endpoint.tool import ToolCallError
from modules.artifacts.image_edits.editable import EDITABLE_FORMATS
from modules.artifacts.markdown_documents.saved_markdown import MARKDOWN_FORMAT
from modules.artifacts.models import Artifact
from modules.artifacts.script_documents.spec import DOCUMENT_FORMATS
from modules.documents.models import Document, DocumentStatus

# A failed or cancelled version is no document the user has.
_KEPT = (DocumentStatus.PENDING, DocumentStatus.PROCESSING, DocumentStatus.READY)

# opencode runs a step's calls together, in threads of this one process: the
# check and the version it guards are claimed under one lock, or two calls
# with one title both pass the check and each makes a v1. Process-local is
# enough while the tool endpoint runs in the one API process (api/server.py:
# uvicorn's default single worker); more workers would need a database-level
# claim instead.
_claiming = threading.Lock()


@contextmanager
def claiming_title(
    session: Session, thread_id: int, title: str | None, format: object
) -> Iterator[None]:
    """Refuse a same title, then let the caller create its version, serialized.

    `title` is None when there is nothing to refuse (an edit naming its
    artifact, or a thread the check cannot see); the creation is still
    serialized, as make_image's start always was. The creating transaction
    commits inside the block; waiting for the job stays outside it.
    """
    with _claiming:
        if title is not None:
            refuse_same_title(session, thread_id, title, format)
        yield


def refuse_same_title(
    session: Session, thread_id: int, title: str, format: object
) -> None:
    """Refuse a new document whose title and format match one the thread rendered."""
    if format not in (
        *DOCUMENT_FORMATS,
        "html",
        MARKDOWN_FORMAT,
        *EDITABLE_FORMATS,
        "comic",
    ):
        return  # the service refuses it, naming the formats
    wanted = _key(title)
    rendered = session.execute(
        select(Artifact.id, Document.title)
        .join(Document, Artifact.document_id == Document.id)
        .where(
            Artifact.chat_thread_id == thread_id,
            Artifact.format == format,
            Document.status.in_(_KEPT),
        )
        .order_by(Artifact.id.desc())
    ).all()
    session.rollback()  # a read only; the version is made in its own transaction
    for artifact_id, existing in rendered:
        if _key(existing) == wanted:
            raise ToolCallError(
                f'This chat already rendered "{existing}" as artifact {artifact_id}: '
                f"pass artifact_id {artifact_id} to change it, or give a new "
                "document a different title."
            )


def _key(title: str) -> str:
    return "".join(title.split()).casefold()
