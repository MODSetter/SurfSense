"""The Studio tool: start a Studio job from the sources the agent names."""

from typing import Any

from fastapi import HTTPException
from sqlalchemy.orm import Session

from modules.agent.thread_folder.layout import SOURCES
from modules.agent.tool_endpoint.refusal_sentence import refusal_sentence
from modules.agent.tool_endpoint.registration import SERVER
from modules.agent.tool_endpoint.rendered_label import TOOL_NAME as RENDER_TOOL
from modules.agent.tool_endpoint.save_markdown import TOOL_NAME as SAVE_MARKDOWN_TOOL
from modules.agent.tool_endpoint.save_page import TOOL_NAME as SAVE_TOOL
from modules.agent.tool_endpoint.tool import Tool, ToolCallError
from modules.agent.tool_endpoint.turn_scope import TurnScope
from modules.artifacts.formats import FORMATS, FORMATS_BY_KEY
from modules.artifacts.image_edits.editable import EDITABLE_FORMATS
from modules.artifacts.markdown_documents.saved_markdown import MARKDOWN_FORMAT
from modules.artifacts.schemas import StudioJobCreate
from modules.artifacts.script_documents.spec import DOCUMENT_FORMATS
from modules.artifacts.service import create_artifact_job
from modules.embedding.active import EmbeddingNotChosenError, require_active_index
from modules.workspaces.models import Workspace

# Studio's own cap on a request's instructions (StudioJobCreate.prompt).
INSTRUCTIONS_CHARS = 2000

# Office files and PDFs are scripts the agent renders, and a web page it writes
# itself (ADR 0066), and so is a Markdown document: Studio's draft keeps none to
# edit. A picture has its own tool, since a draft hands the agent nothing to look
# at or place; so does a comic, whose pages the agent draws and checks before it
# binds them.
_KEYS = [
    fmt.key
    for fmt in FORMATS
    if fmt.key
    not in (*DOCUMENT_FORMATS, "html", MARKDOWN_FORMAT, *EDITABLE_FORMATS, "comic")
]

# Written out flat, and the same on every turn, so a local model's prompt cache holds.
LISTING: dict[str, Any] = {
    "name": "create_artifact",
    "description": (
        "Start a Studio job that makes a deliverable from the user's sources, such "
        "as a quiz, a mind map or a podcast. It returns at once; the result appears "
        "in Studio when it is ready."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "format": {
                "type": "string",
                "enum": _KEYS,
                "description": "What to make.",
            },
            "source_ids": {
                "type": "array",
                "items": {"type": "integer"},
                "description": (
                    "The sources to make it from: the number in brackets at the "
                    f"end of each file name in {SOURCES}/."
                ),
            },
            "instructions": {
                "type": "string",
                "description": (
                    "What the user asked for: the focus, the audience, the length. "
                    f"At most {INSTRUCTIONS_CHARS:,} characters."
                ),
            },
        },
        "required": ["format", "source_ids"],
    },
}


def start(session: Session, scope: TurnScope, arguments: dict[str, Any]) -> str:
    """Start the job as Studio's own route would; Studio's reason when it cannot."""
    key = arguments.get("format")
    if key in DOCUMENT_FORMATS:
        raise ToolCallError(
            "Make a Word document, a PDF, a PowerPoint deck or an Excel workbook "
            f"with {SERVER}_{RENDER_TOOL}, after loading the surfsense-documents skill."
        )
    if key == "html":
        raise ToolCallError(
            f"Write a web page yourself and keep it with {SERVER}_{SAVE_TOOL}, "
            "after loading the surfsense-html skill."
        )
    if key == MARKDOWN_FORMAT:
        raise ToolCallError(
            "Write a Markdown document yourself and keep it with "
            f"{SERVER}_{SAVE_MARKDOWN_TOOL}, after loading the surfsense-markdown skill."
        )
    fmt = FORMATS_BY_KEY.get(key) if key in _KEYS else None
    if fmt is None:
        raise ToolCallError(f"Name a format, one of: {', '.join(_KEYS)}.")
    source_ids = arguments.get("source_ids")
    if (
        not isinstance(source_ids, list)
        or not source_ids
        or not all(isinstance(source_id, int) for source_id in source_ids)
    ):
        raise ToolCallError(
            "Name at least one source: the number in brackets at the end of its "
            f"file name in {SOURCES}/."
        )
    scope.refuse_unselected(source_ids)
    instructions = arguments.get("instructions")
    if instructions is not None and (
        not isinstance(instructions, str)
        or len(instructions.strip()) > INSTRUCTIONS_CHARS
    ):
        raise ToolCallError(
            f"Give the instructions as text of at most {INSTRUCTIONS_CHARS:,} characters."
        )
    # Studio's route refuses the same way: its passages are found through the index.
    try:
        require_active_index(session)
    except EmbeddingNotChosenError as error:
        raise ToolCallError(
            "Studio is not ready on this computer: no embedding model is chosen yet."
        ) from error
    workspace = session.get(Workspace, scope.workspace_id)
    if workspace is None:
        raise ToolCallError("This workspace no longer exists.")
    payload = StudioJobCreate(
        format=fmt.key, document_ids=source_ids, prompt=instructions or None
    )
    try:
        create_artifact_job(session, workspace, payload)
    except HTTPException as refused:
        raise ToolCallError(
            f'Studio could not start "{fmt.label}": {refusal_sentence(refused.detail)}'
        ) from refused
    count = len(set(source_ids))
    sources = "source" if count == 1 else "sources"
    return (
        f'Studio started "{fmt.label}" from {count} {sources}. It appears in Studio '
        "when it is ready."
    )


CREATE_ARTIFACT = Tool(listing=LISTING, run=start)
