"""The Markdown tool as opencode's MCP client calls it: a document the agent wrote, kept as a version in Studio."""

import asyncio
import time

import pytest
from sqlalchemy import Engine

from modules.agent.tool_endpoint import same_title_documents, save_markdown
from modules.artifacts.models import Artifact, ArtifactFileRole
from modules.artifacts.studio_documents.recipe import RECIPE_KEY
from modules.documents.models import Document, DocumentStatus, DocumentType
from shared.config import get_storage_settings
from shared.db import create_session_factory
from tests.integration.agent.tool_endpoint_client import ToolEndpoint
from tests.integration.worker.conftest import stub_model  # noqa: F401

# The job indexes the document's text; the stub stands in for the embedder.
pytestmark = [pytest.mark.integration, pytest.mark.usefixtures("stub_model")]

NOTES = """\
# Q3 revenue

Revenue rose 12% to 4.2 million.

- Europe led the growth.
"""


def _write(tools: ToolEndpoint, workspace_id: int, name: str, body: str | bytes) -> str:
    """The file in the thread's outputs folder, and the path the agent names it by."""
    path = tools.folder(workspace_id) / "outputs" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(body, bytes):
        path.write_bytes(body)
    else:
        path.write_text(body, encoding="utf-8", newline="")
    return f"outputs/{name}"


def _artifact_id(text: str) -> int:
    return int(text.split(",")[0].removeprefix("Rendered artifact "))


async def _listed(tools: ToolEndpoint, workspace_id: int) -> list[dict]:
    reply = await tools.client.get(f"/workspaces/{workspace_id}/artifacts")
    return reply.json()


async def test_saved_markdown_is_a_ready_studio_markdown_version(
    tools: ToolEndpoint, studio_worker: None, engine: Engine
) -> None:
    """Studio lists it as Markdown, its body is the file, and it downloads as .md."""
    workspace_id = await tools.workspace()
    path = _write(tools, workspace_id, "q3.md", NOTES)

    text, is_error = await tools.call(
        workspace_id, "save_markdown", {"path": path, "title": "Q3 revenue"}
    )

    assert is_error is False, text
    artifact_id = _artifact_id(text)
    assert (
        text.splitlines()[0]
        == f"Rendered artifact {artifact_id}, version 1: Q3 revenue"
    )
    assert "Revenue rose 12% to 4.2 million." in text
    (listed,) = await _listed(tools, workspace_id)
    assert (listed["format"], listed["status"]) == ("summary", "ready")
    assert listed["version"] == {"root_id": artifact_id, "number": 1, "parent_id": None}
    assert listed["refinable"] is False
    with create_session_factory(engine)() as session:
        artifact = session.get(Artifact, artifact_id)
        assert artifact is not None
        assert artifact.document.content == NOTES
        primary = next(f for f in artifact.files if f.role is ArtifactFileRole.PRIMARY)
        assert (primary.mime_type, primary.original_filename) == (
            "text/markdown",
            "Q3 revenue.md",
        )
        stored = get_storage_settings().data_dir / primary.storage_key
        assert stored.read_text(encoding="utf-8") == NOTES


async def test_saving_with_its_artifact_id_makes_the_next_version(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """An edit keeps the document: same root, the next number."""
    workspace_id = await tools.workspace()
    path = _write(tools, workspace_id, "q3.md", NOTES)
    first, _ = await tools.call(
        workspace_id, "save_markdown", {"path": path, "title": "Q3"}
    )
    root = _artifact_id(first)
    _write(tools, workspace_id, "q3.md", NOTES.replace("12%", "14%"))

    text, is_error = await tools.call(
        workspace_id,
        "save_markdown",
        {"path": path, "title": "Q3", "artifact_id": root},
    )

    assert is_error is False, text
    assert text.splitlines()[0].endswith("version 2: Q3")
    assert "Revenue rose 14%" in text
    newest = next(a for a in await _listed(tools, workspace_id) if a["id"] != root)
    assert newest["version"] == {"root_id": root, "number": 2, "parent_id": root}


async def test_a_title_the_thread_saved_again_without_artifact_id_is_refused(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """A model leaving artifact_id out of an edit gets the id, not a second document."""
    workspace_id = await tools.workspace()
    path = _write(tools, workspace_id, "q3.md", NOTES)
    first, _ = await tools.call(
        workspace_id, "save_markdown", {"path": path, "title": "Q3"}
    )

    text, is_error = await tools.call(
        workspace_id, "save_markdown", {"path": path, "title": " q3 "}
    )

    assert is_error is True
    assert f"pass artifact_id {_artifact_id(first)}" in text


async def test_two_calls_at_once_with_one_title_save_one_document(
    tools: ToolEndpoint, studio_worker: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """opencode runs a step's calls together; the second must see the first's row."""
    checked = same_title_documents.refuse_same_title

    def slowly(*args: object) -> None:
        checked(*args)
        time.sleep(0.3)  # both calls past the check, were they not held apart

    monkeypatch.setattr(same_title_documents, "refuse_same_title", slowly)
    workspace_id = await tools.workspace()
    path = _write(tools, workspace_id, "q3.md", NOTES)
    call = {"path": path, "title": "Q3"}

    results = await asyncio.gather(
        tools.call(workspace_id, "save_markdown", call),
        tools.call(workspace_id, "save_markdown", call),
    )

    assert sorted(is_error for _, is_error in results) == [False, True]
    refused = next(text for text, is_error in results if is_error)
    assert "pass artifact_id" in refused
    assert len(await _listed(tools, workspace_id)) == 1


@pytest.mark.parametrize(
    ("path", "says"),
    [
        ("sources/q3.md", "under outputs/"),
        ("outputs/../sources/q3.md", "under outputs/"),
        ("outputs/missing.md", "There is no file"),
        ("outputs/q3.html", ".md"),
    ],
)
async def test_a_path_it_may_not_read_is_refused(
    tools: ToolEndpoint, path: str, says: str
) -> None:
    """Only a Markdown file under the thread's own outputs/ is saved."""
    workspace_id = await tools.workspace()
    _write(tools, workspace_id, "q3.html", NOTES)
    (tools.folder(workspace_id) / "sources").mkdir(parents=True, exist_ok=True)
    (tools.folder(workspace_id) / "sources" / "q3.md").write_text(NOTES)

    text, is_error = await tools.call(
        workspace_id, "save_markdown", {"path": path, "title": "Q3"}
    )

    assert is_error is True
    assert says in text


async def test_a_link_out_of_outputs_is_refused(tools: ToolEndpoint) -> None:
    """A link is followed before the check, so it cannot point at a source."""
    workspace_id = await tools.workspace()
    secret = tools.folder(workspace_id) / "sources" / "secret.md"
    secret.parent.mkdir(parents=True, exist_ok=True)
    secret.write_text(NOTES)
    outputs = tools.folder(workspace_id) / "outputs"
    outputs.mkdir(parents=True, exist_ok=True)
    (outputs / "q3.md").symlink_to(secret)

    text, is_error = await tools.call(
        workspace_id, "save_markdown", {"path": "outputs/q3.md", "title": "Q3"}
    )

    assert is_error is True
    assert "under outputs/" in text


@pytest.mark.parametrize(
    ("body", "says"),
    [(b"\xff\xfe# x", "UTF-8"), ("   \n", "empty")],
)
async def test_a_file_that_is_no_document_is_refused(
    tools: ToolEndpoint, body: str | bytes, says: str
) -> None:
    """The refusal names what to fix."""
    workspace_id = await tools.workspace()
    path = _write(tools, workspace_id, "q3.md", body)

    text, is_error = await tools.call(
        workspace_id, "save_markdown", {"path": path, "title": "Q3"}
    )

    assert is_error is True
    assert says in text


async def test_a_document_over_the_size_limit_is_refused(
    tools: ToolEndpoint, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Refused before it is read, so a runaway file costs nothing."""
    monkeypatch.setattr(save_markdown, "MARKDOWN_BYTES", 10)
    workspace_id = await tools.workspace()
    path = _write(tools, workspace_id, "q3.md", NOTES)

    text, is_error = await tools.call(
        workspace_id, "save_markdown", {"path": path, "title": "Q3"}
    )

    assert is_error is True
    assert "larger than" in text


async def test_a_markdown_document_studio_made_is_not_continued(
    tools: ToolEndpoint, engine: Engine
) -> None:
    """Only a document this tool saved takes a next version here."""
    workspace_id = await tools.workspace()
    with create_session_factory(engine)() as session:
        document = Document(
            workspace_id=workspace_id,
            title="Studio summary",
            document_type=DocumentType.ARTIFACT,
            status=DocumentStatus.READY,
        )
        session.add(document)
        session.flush()
        artifact = Artifact(
            document_id=document.id,
            workspace_id=workspace_id,
            format="summary",
            artifact_metadata={RECIPE_KEY: {"kind": "draft"}},
        )
        session.add(artifact)
        session.commit()
        studio_id = artifact.id
    path = _write(tools, workspace_id, "q3.md", NOTES)

    text, is_error = await tools.call(
        workspace_id,
        "save_markdown",
        {"path": path, "title": "Q3", "artifact_id": studio_id},
    )

    assert is_error is True
    assert "new document" in text


async def test_studio_is_not_asked_for_a_markdown_document(tools: ToolEndpoint) -> None:
    """The agent writes its own Markdown, as it writes its own web page."""
    workspace_id = await tools.workspace()

    text, is_error = await tools.call(
        workspace_id, "create_artifact", {"format": "summary", "source_ids": [1]}
    )

    assert is_error is True
    assert "surfsense_save_markdown" in text
    assert "surfsense-markdown" in text


async def test_reading_a_saved_documents_script_names_its_working_file(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """It keeps no script, but it was not made by Studio: the agent edits its file."""
    workspace_id = await tools.workspace()
    path = _write(tools, workspace_id, "q3.md", NOTES)
    saved, _ = await tools.call(
        workspace_id, "save_markdown", {"path": path, "title": "Q3"}
    )
    artifact_id = _artifact_id(saved)

    text, is_error = await tools.call(
        workspace_id, "read_document", {"artifact_id": artifact_id}
    )

    assert is_error is True
    assert "made by Studio" not in text
    assert f"edit {path} and save it again with artifact_id {artifact_id}" in text
