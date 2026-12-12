"""Keep a Markdown document the agent wrote as a version in Studio's Markdown format.

Waits for the index, so the result carries the text Studio will show and search.
"""

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from modules.agent.thread_folder.layout import OUTPUTS
from modules.agent.tool_endpoint.failed_renders import (
    RENDERS,
    FailedRunError,
    stop_after_three_failures,
)
from modules.agent.tool_endpoint.job_outcome import wait_for_outcome
from modules.agent.tool_endpoint.ready_version import read_ready
from modules.agent.tool_endpoint.registration import TOOL_CALL_SECONDS
from modules.agent.tool_endpoint.rendered_label import (
    RenderedArtifact,
    first_line,
    queued_line,
)
from modules.agent.tool_endpoint.same_title_documents import claiming_title
from modules.agent.tool_endpoint.tool import Tool, ToolCallError
from modules.agent.tool_endpoint.turn_scope import TurnScope
from modules.artifacts.markdown_documents.saved_markdown import (
    MARKDOWN_FORMAT,
    MarkdownRefusedError,
    save_markdown_version,
)
from modules.artifacts.script_documents.version import version_of
from modules.documents.models import DocumentStatus

# Text only: a few hundred pages of prose. Anything larger belongs in several documents.
MARKDOWN_BYTES = 1024 * 1024
WAIT_SECONDS = 60
CALL_SECONDS = TOOL_CALL_SECONDS - 10
TEXT_CHARS = 1500
SUFFIXES = (".md", ".markdown")

TOOL_NAME = "save_markdown"

LISTING: dict[str, Any] = {
    "name": TOOL_NAME,
    "description": (
        "Keep a Markdown document you wrote as a .md file under outputs/ in Studio, "
        "as a new version. Load the surfsense-markdown skill first. Waits until it "
        "is ready, then returns the artifact's id and version and its opening text."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": (
                    "The document's file, from your folder: outputs/<name>.md. It "
                    "stays where it is, for the next edit."
                ),
            },
            "title": {
                "type": "string",
                "description": "The document's title, as Studio lists it.",
            },
            "artifact_id": {
                "type": "integer",
                "description": (
                    "To change a document you saved: its artifact id. The result "
                    "is its next version. Leave out for a new document."
                ),
            },
        },
        "required": ["path", "title"],
    },
}


@dataclass(frozen=True)
class _Request:
    path: str
    title: str
    base_artifact_id: int | None


def save(session: Session, scope: TurnScope, arguments: dict[str, Any]) -> str:
    """Check and store the document in one short transaction, wait for its index, and show its start."""
    deadline = time.monotonic() + CALL_SECONDS
    request = _request(arguments)
    file = _working_file(scope.folder, request.path)
    text = _text(file)
    working = file.relative_to(scope.folder.resolve()).as_posix()
    try:
        with claiming_title(
            session,
            scope.thread_id,
            request.title if request.base_artifact_id is None and scope.known else None,
            MARKDOWN_FORMAT,
        ):
            artifact = save_markdown_version(
                session,
                scope.workspace_id,
                title=request.title,
                text=text.encode("utf-8"),
                working_path=working,
                base_artifact_id=request.base_artifact_id,
                chat_thread_id=scope.thread_id if scope.known else None,
            )
    except MarkdownRefusedError as refused:
        session.rollback()
        raise ToolCallError(str(refused)) from refused
    version = version_of(artifact.artifact_metadata)
    assert version is not None  # the service gave it one
    saved = RenderedArtifact(
        artifact.id, " ".join(request.title.split()), version.number
    )

    outcome = wait_for_outcome(
        session, artifact.id, min(WAIT_SECONDS, deadline - time.monotonic())
    )
    if outcome is None:
        raise ToolCallError(f"Artifact {artifact.id} was deleted before it was ready.")
    if outcome.status is DocumentStatus.FAILED:
        raise FailedRunError(
            f'Version {saved.version} of "{saved.title}" (artifact {saved.id}) '
            f"failed: {outcome.error_message or 'no reason given'}\n\n"
            f"Save it again with artifact_id {saved.id}; if it fails the same way, "
            "tell the user what failed."
        )
    if outcome.status is DocumentStatus.CANCELLED:
        raise ToolCallError(
            f"Artifact {saved.id} was cancelled in Studio. Ask the user before "
            "saving it again."
        )
    if outcome.status is not DocumentStatus.READY:
        return (
            f"{queued_line(saved)}\nIt is still being indexed, behind other Studio "
            "work, and appears in Studio when ready: tell the user so, and do not "
            "save it again."
        )
    read = read_ready(session, saved.id, deadline)
    if read is None:
        return (
            f"{first_line(saved)}\nIt is ready in Studio. Its text could not be read "
            "while Studio was busy: tell the user it is ready, and do not save it again."
        )
    _, body, _ = read
    return "\n".join(
        [
            first_line(saved),
            "A Markdown document in Studio. Its text begins:",
            "",
            _opening(body),
            "",
            f"Its working file is {working}: to change the document, edit that file "
            f"and save it again with artifact_id {saved.id}.",
        ]
    )


def _request(arguments: dict[str, Any]) -> _Request:
    path, title = arguments.get("path"), arguments.get("title")
    base = arguments.get("artifact_id")
    if not isinstance(path, str) or not path.strip():
        raise ToolCallError("Give the document's path, such as outputs/notes.md.")
    if not isinstance(title, str):
        raise ToolCallError("Give the document a title.")
    if base is not None and (not isinstance(base, int) or isinstance(base, bool)):
        raise ToolCallError(
            "artifact_id must be the number of a document you saved, or left out."
        )
    return _Request(path.strip(), title, base)


def _working_file(folder: Path, path: str) -> Path:
    """The file under the thread's outputs/, links followed, so none points out of it."""
    outputs = (folder / OUTPUTS).resolve()
    file = (folder / path).resolve()
    if not file.is_relative_to(outputs):
        raise ToolCallError(
            f"Save only a document under {OUTPUTS}/ in your folder, such as "
            f"{OUTPUTS}/notes.md."
        )
    if file.suffix.lower() not in SUFFIXES:
        raise ToolCallError("The document's file must end in .md.")
    if not file.is_file():
        raise ToolCallError(
            f"There is no file at {path}: write the document there first."
        )
    return file


def _text(file: Path) -> str:
    """The document as the agent wrote it; refused when it cannot be one."""
    size = file.stat().st_size
    if size > MARKDOWN_BYTES:  # refused before it is read
        raise ToolCallError(
            f"The document is {size:,} bytes, larger than {MARKDOWN_BYTES:,}: "
            "split it into several documents."
        )
    try:
        text = file.read_bytes().decode("utf-8")
    except UnicodeDecodeError as error:
        raise ToolCallError("The document must be UTF-8 text.") from error
    if not text.strip():
        raise ToolCallError("The document is empty: write its text first.")
    return text


def _opening(text: str) -> str:
    if len(text) <= TEXT_CHARS:
        return text
    return f"{text[:TEXT_CHARS]}… ({len(text) - TEXT_CHARS:,} more characters)"


SAVE_MARKDOWN = Tool(
    listing=LISTING, run=stop_after_three_failures(save, RENDERS), waits=True
)
