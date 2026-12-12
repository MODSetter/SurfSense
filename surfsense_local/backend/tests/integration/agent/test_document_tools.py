"""The document tools as opencode's MCP client calls them: render, read, and list images."""

import asyncio
import base64
import logging
import re
import sqlite3
import threading
import time
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import Engine, select, update

from modules.agent.previews import Previews
from modules.agent.previews.inline_images import (
    INLINE_LONG_SIDE,
    INLINE_PIXELS,
    inline_image,
)
from modules.agent.tool_endpoint import (
    list_images,
    render_document,
    same_title_documents,
    version_pages,
)
from modules.agent.tool_endpoint.failed_renders import begin_turn
from modules.agent.tool_endpoint.offered_tools import IMAGES_LEFT_OUT
from modules.artifacts.models import Artifact
from modules.artifacts.script_documents.service import create_script_document
from modules.artifacts.script_documents.spec import DocumentSpec
from modules.artifacts.script_documents.version import ArtifactVersion
from modules.artifacts.studio_documents.recipe import RECIPE_KEY, drafted
from modules.artifacts.studio_documents.service import create_refine_version
from modules.documents.models import Document, DocumentStatus, DocumentType
from modules.documents.source_figures.layout import figures_dir, write_index
from modules.documents.tasks import extract_figures
from modules.workspaces.models import Workspace
from shared.config import get_storage_settings
from shared.db import create_session_factory
from shared.queue import ingest_queue
from tests.integration.agent.conftest import MAX_PATH, declare_image_input
from tests.integration.agent.tool_endpoint_client import ToolEndpoint
from tests.integration.worker.conftest import stub_model  # noqa: F401
from tests.office_stand_in import office_on

# The job indexes what the script wrote; the stub stands in for the embedder.
pytestmark = [
    pytest.mark.integration,
    pytest.mark.usefixtures("stub_model", "model_reads_images"),
]

STOP = "If this is your third failed run for this request, stop and tell the user what failed."

WORD = """\
import os
import docx

document = docx.Document()
document.add_heading("Client proposal", level=1)
document.add_paragraph("We propose a two-phase rollout for Halvorsen Freight.")
document.add_paragraph("{closing}")
document.save(os.environ["OUTPUT_PATH"])
"""

PDF = """\
import os
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

drawing = canvas.Canvas(os.environ["OUTPUT_PATH"], pagesize=A4)
for page in ("Cover", "Pricing"):
    drawing.drawString(72, 760, page)
    drawing.showPage()
drawing.save()
"""

LOGO = """\
import os
import docx

document = docx.Document()
document.add_picture(os.path.join(os.environ["IMAGES_DIR"], "{name}.png"))
document.save(os.environ["OUTPUT_PATH"])
"""

FAILING = "rows = []\nraise ValueError('the pricing table is empty')\n"

# A page 2 pt wide and 200 inches tall, as a script steered by a source might make.
STRIP = """\
import os
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

drawing = canvas.Canvas(os.environ["OUTPUT_PATH"], pagesize=A4)
drawing.drawString(72, 760, "Cover")
drawing.showPage()
drawing.setPageSize((2, 14400))
drawing.showPage()
drawing.save()
"""


def render(**arguments: object) -> dict[str, object]:
    """A render call's arguments: a Word document unless told otherwise."""
    return {
        "title": "Client proposal",
        "format": "docx",
        "script": WORD.format(closing="Signed."),
        **arguments,
    }


def _artifact_id(text: str) -> int:
    """The artifact a successful render names on its first line."""
    return int(text.split(",")[0].removeprefix("Rendered artifact "))


def _decoded(item: dict) -> Image.Image:
    """An image item as the model's provider decodes it."""
    with Image.open(BytesIO(base64.b64decode(item["data"]))) as image:
        image.load()
        return image.copy()


def _blank_page(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (1000, 1415), "white").save(path, format="PNG")


async def _listed(tools: ToolEndpoint, workspace_id: int) -> list[dict]:
    reply = await tools.client.get(f"/workspaces/{workspace_id}/artifacts")
    return reply.json()


def _source(
    engine: Engine,
    workspace_id: int,
    status: DocumentStatus = DocumentStatus.READY,
    document_type: DocumentType = DocumentType.FILE,
) -> int:
    with create_session_factory(engine)() as session:
        source = Document(
            workspace_id=workspace_id,
            title="Logo.png",
            document_type=document_type,
            status=status,
            content="Halvorsen Freight logo",
        )
        session.add(source)
        session.commit()
        return source.id


def _logo_source(engine: Engine, workspace_id: int) -> int:
    """A logo uploaded as a source, its one figure kept as ingest keeps it."""
    source_id = _source(engine, workspace_id)
    folder = get_storage_settings().document_dir(workspace_id, source_id)
    folder.mkdir(parents=True)
    logo = BytesIO()
    Image.new("RGB", (40, 20), "red").save(logo, format="PNG")
    (folder / "Logo.png").write_bytes(logo.getvalue())
    extract_figures.call_local(source_id)
    return source_id


def _report_source(engine: Engine, workspace_id: int) -> int:
    """A report whose ingest kept two figures, one with a caption."""
    source_id = _source(engine, workspace_id)
    folder = figures_dir(get_storage_settings().document_dir(workspace_id, source_id))
    folder.mkdir(parents=True)
    for n in (1, 2):
        Image.new("RGB", (1200, 800), "blue").save(folder / f"{n}.png")
    write_index(
        folder,
        [
            {
                "n": 1,
                "caption": "Figure 2. Yearly costs",
                "page": 3,
                "width": 1200,
                "height": 800,
            },
            {"n": 2, "caption": None, "page": 5, "width": 1200, "height": 800},
        ],
        None,
    )
    return source_id


async def test_a_render_waits_for_the_ready_document_and_says_what_it_made(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """The model learns the artifact, its version, its size and its opening text."""
    workspace_id = await tools.workspace()

    text, is_error = await tools.call(workspace_id, "render_document", render())

    assert is_error is False, text
    artifact_id = _artifact_id(text)
    assert text.splitlines()[0] == (
        f"Rendered artifact {artifact_id}, version 1: Client proposal"
    )
    assert "3 paragraphs" in text
    assert "We propose a two-phase rollout for Halvorsen Freight." in text
    (listed,) = await _listed(tools, workspace_id)
    assert (listed["id"], listed["status"], listed["spec_kind"]) == (
        artifact_id,
        "ready",
        "python",
    )
    assert listed["version"] == {"root_id": artifact_id, "number": 1, "parent_id": None}


async def test_a_render_with_every_optional_id_sent_as_zero_makes_a_new_document(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """OpenAI's models fill every field, so an id they do not mean arrives as 0."""
    workspace_id = await tools.workspace()

    text, is_error = await tools.call(
        workspace_id,
        "render_document",
        render(artifact_id=0, template_source_id=0, images=[]),
    )

    assert is_error is False, text
    assert text.splitlines()[0].endswith("version 1: Client proposal")


async def test_a_render_naming_its_artifact_makes_the_next_version(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """An edit keeps the document: same root, the next number, the old version kept."""
    workspace_id = await tools.workspace()
    first, _ = await tools.call(workspace_id, "render_document", render())
    first_id = _artifact_id(first)

    second, is_error = await tools.call(
        workspace_id,
        "render_document",
        render(script=WORD.format(closing="Kind regards."), artifact_id=first_id),
    )

    assert is_error is False, second
    second_id = _artifact_id(second)
    assert second.startswith(f"Rendered artifact {second_id}, version 2:")
    assert "Kind regards." in second
    versions = {a["id"]: a["version"] for a in await _listed(tools, workspace_id)}
    assert versions[second_id] == {
        "root_id": first_id,
        "number": 2,
        "parent_id": first_id,
    }


async def test_rendering_a_title_the_thread_has_again_without_artifact_id_is_refused(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """Weaker models left artifact_id out of edits, so a change became a second document."""
    workspace_id = await tools.workspace()
    first, _ = await tools.call(workspace_id, "render_document", render())
    first_id = _artifact_id(first)

    text, is_error = await tools.call(
        workspace_id, "render_document", render(title="  client  PROPOSAL ")
    )

    assert is_error is True
    assert f"artifact_id {first_id}" in text
    assert "different title" in text
    assert len(await _listed(tools, workspace_id)) == 1


async def test_two_calls_at_once_with_one_title_render_one_document(
    tools: ToolEndpoint, studio_worker: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """opencode runs a step's calls together; the second must see the first's row."""
    checked = same_title_documents.refuse_same_title

    def slowly(*args: object) -> None:
        checked(*args)
        time.sleep(0.3)  # both calls past the check, were they not held apart

    monkeypatch.setattr(same_title_documents, "refuse_same_title", slowly)
    workspace_id = await tools.workspace()

    results = await asyncio.gather(
        tools.call(workspace_id, "render_document", render()),
        tools.call(workspace_id, "render_document", render()),
    )

    assert sorted(is_error for _, is_error in results) == [False, True]
    refused = next(text for text, is_error in results if is_error)
    assert "pass artifact_id" in refused
    assert len(await _listed(tools, workspace_id)) == 1


async def test_a_title_the_thread_has_in_another_format_starts_its_own_document(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """ "Now a PDF version" is a new document, as the version switcher shows one format."""
    workspace_id = await tools.workspace()
    await tools.call(workspace_id, "render_document", render())

    text, is_error = await tools.call(
        workspace_id, "render_document", render(format="pdf", script=PDF)
    )

    assert is_error is False, text
    assert len(await _listed(tools, workspace_id)) == 2


async def test_a_title_another_thread_rendered_is_not_refused(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """Only this chat's documents are ones the model may mean to change."""
    workspace_id = await tools.workspace()
    await tools.call(workspace_id, "render_document", render())

    text, is_error = await tools.call(
        workspace_id, "render_document", render(), thread=tools.thread(workspace_id)
    )

    assert is_error is False, text


async def test_a_same_title_refusal_is_not_a_failed_run(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """The model that ran nothing has three tries left to make the edit."""
    workspace_id = await tools.workspace()
    first, _ = await tools.call(workspace_id, "render_document", render())
    for _ in range(3):
        await tools.call(workspace_id, "render_document", render())

    text, is_error = await tools.call(
        workspace_id, "render_document", render(artifact_id=_artifact_id(first))
    )

    assert is_error is False, text
    assert text.startswith("Rendered artifact ")


async def test_a_pdf_render_shows_its_pages_as_images(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """Each page comes with the result: no step to skip and no path to retype."""
    workspace_id = await tools.workspace()

    text, images, is_error = await tools.call_content(
        workspace_id, "render_document", render(format="pdf", script=PDF)
    )

    assert is_error is False, text
    artifact_id = _artifact_id(text)
    assert "2 pages" in text
    assert [item["mimeType"] for item in images] == ["image/jpeg", "image/jpeg"]
    for item in images:
        page = _decoded(item)
        assert page.width * page.height <= INLINE_PIXELS
        assert max(page.size) <= INLINE_LONG_SIDE
        assert page.height > page.width
    assert "come with this result as images, in order: page 1, page 2." in text
    assert f"outputs/previews/{artifact_id}-v1/" in text
    folder = tools.folder(workspace_id)
    for n in (1, 2):
        kept = folder / "outputs" / "previews" / f"{artifact_id}-v1" / f"page-{n}.png"
        with Image.open(kept) as image:
            assert image.width == 1000
    assert "headers and footers" not in text


async def test_a_model_that_cannot_read_images_is_drawn_no_previews(
    tools: ToolEndpoint, studio_worker: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """It would be shown none of them, and a Word preview waits up to 30 s on Electron."""
    declare_image_input(False)
    drawn: list[object] = []
    monkeypatch.setattr(
        version_pages, "previews_for", lambda *args, **kwargs: drawn.append(args)
    )
    workspace_id = await tools.workspace()

    text, images, is_error = await tools.call_content(
        workspace_id, "render_document", render()
    )

    assert is_error is False, text
    assert drawn == []
    assert images == []
    assert "No page previews: the selected model cannot read images" in text


async def test_a_word_render_without_the_desktop_app_says_why_it_has_no_previews(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """Word pages are drawn by Electron, which no test and no Docker stack runs."""
    workspace_id = await tools.workspace()

    text, images, is_error = await tools.call_content(
        workspace_id, "render_document", render()
    )

    assert is_error is False, text
    assert images == []
    assert "No page previews: Word pages are drawn by the SurfSense desktop app" in text


async def test_word_previews_say_they_leave_out_headers_and_footers(
    tools: ToolEndpoint, studio_worker: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A header logo the preview cannot show is not a missing image to render again for."""
    workspace_id = await tools.workspace()

    def previews_for(artifact: Artifact, folder: Path, time_left: float) -> Previews:
        page = folder / "outputs" / "previews" / f"{artifact.id}-v1" / "page-1.png"
        _blank_page(page)
        return Previews([page])

    monkeypatch.setattr(version_pages, "previews_for", previews_for)

    text, images, is_error = await tools.call_content(
        workspace_id, "render_document", render()
    )

    assert is_error is False, text
    assert len(images) == 1
    assert "in order: page 1." in text
    assert "shows headers, footers and watermarks" in text


async def test_a_page_too_long_and_thin_to_draw_is_named_beside_the_others(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """The pages that could be drawn are listed, and the model learns which one was not."""
    workspace_id = await tools.workspace()

    text, images, is_error = await tools.call_content(
        workspace_id, "render_document", render(format="pdf", script=STRIP)
    )

    assert is_error is False, text
    assert len(images) == 1
    (shown,) = [line for line in text.splitlines() if "in order:" in line]
    assert shown.endswith("in order: page 1.")
    assert "Page 2 was not drawn" in text


async def test_a_page_that_cannot_be_attached_is_named_and_the_others_still_shown(
    tools: ToolEndpoint, studio_worker: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The version is made: a page that breaks costs that page, not the result."""

    def page_2_breaks(path: Path):
        if path.name == "page-2.png":
            raise OSError("cannot identify image file")
        return inline_image(path)

    monkeypatch.setattr(version_pages, "inline_image", page_2_breaks)
    workspace_id = await tools.workspace()

    text, images, is_error = await tools.call_content(
        workspace_id, "render_document", render(format="pdf", script=PDF)
    )

    assert is_error is False, text
    artifact_id = _artifact_id(text)
    assert text.startswith(f"Rendered artifact {artifact_id}, version 1:")
    assert len(images) == 1
    assert "in order: page 1." in text
    assert (
        f"Page 2 could not be attached; open outputs/previews/{artifact_id}-v1/"
        "page-2.png with read." in text
    )


async def test_a_render_whose_pages_all_fail_to_attach_says_it_has_no_previews(
    tools: ToolEndpoint, studio_worker: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No images, and no sentence saying some came."""

    def broken(path: Path):
        raise OSError("cannot identify image file")

    monkeypatch.setattr(version_pages, "inline_image", broken)
    workspace_id = await tools.workspace()

    text, images, is_error = await tools.call_content(
        workspace_id, "render_document", render(format="pdf", script=PDF)
    )

    assert is_error is False, text
    assert images == []
    assert "No page previews:" in text
    assert "come with this result" not in text


async def test_a_model_switched_to_text_only_during_the_render_is_sent_no_images(
    tools: ToolEndpoint,
    studio_worker: None,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """opencode would turn each image into an error the model is told to report."""
    workspace_id = await tools.workspace()

    def previews_for(artifact: Artifact, folder: Path, time_left: float) -> Previews:
        page = folder / "outputs" / "previews" / f"{artifact.id}-v1" / "page-1.png"
        _blank_page(page)
        declare_image_input(False)
        return Previews([page])

    monkeypatch.setattr(version_pages, "previews_for", previews_for)

    with caplog.at_level(logging.WARNING):
        text, images, is_error = await tools.call_content(
            workspace_id, "render_document", render(format="pdf", script=PDF)
        )

    assert is_error is False, text
    assert images == []
    assert any(record.levelno == logging.WARNING for record in caplog.records)
    # The text still promises images, so the model must learn none came.
    assert text.endswith(IMAGES_LEFT_OUT), text


async def test_the_word_preview_gets_only_the_time_the_call_has_left(
    tools: ToolEndpoint, studio_worker: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """opencode gives up on the whole call, so the preview cannot have its full 30 s late in it."""
    given: list[float] = []

    def previews_for(_artifact: Artifact, _folder: Path, time_left: float) -> Previews:
        given.append(time_left)
        return Previews([], "not drawn in this test")

    monkeypatch.setattr(version_pages, "previews_for", previews_for)
    monkeypatch.setattr(render_document, "CALL_SECONDS", 20)
    workspace_id = await tools.workspace()

    text, is_error = await tools.call(workspace_id, "render_document", render())

    assert is_error is False, text
    (time_left,) = given
    assert 0 < time_left < 20


async def test_a_render_stops_waiting_when_the_call_must_answer(
    tools: ToolEndpoint, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Time spent before the wait comes out of it: the call answers before opencode gives up."""
    monkeypatch.setattr(render_document, "CALL_SECONDS", 1)
    workspace_id = await tools.workspace()
    started = time.monotonic()

    text, is_error = await tools.call(workspace_id, "render_document", render())

    assert time.monotonic() - started < render_document.WAIT_SECONDS / 10
    assert is_error is False
    assert "appears in Studio when it is ready" in text


def _fail_while_holding_the_write_lock(engine: Engine, seconds: float) -> None:
    """Fail the first artifact's job as the worker would, holding the lock past the busy wait."""
    with create_session_factory(engine)() as session:
        while (document_id := session.scalar(select(Artifact.document_id))) is None:
            session.commit()
            time.sleep(0.05)
        session.execute(
            update(Document)
            .where(Document.id == document_id)
            .values(status=DocumentStatus.FAILED, error_message="the disk is full")
        )
        time.sleep(seconds)
        session.commit()


async def test_a_render_waits_out_a_write_that_holds_the_database_past_the_busy_wait(
    tools: ToolEndpoint, engine: Engine
) -> None:
    """Studio holds the write lock while it embeds a long document; the wait looks again."""
    workspace_id = await tools.workspace()
    # SQLite's busy wait gives up after 5 s (shared.db).
    worker = threading.Thread(
        target=_fail_while_holding_the_write_lock, args=(engine, 6.0), daemon=True
    )
    worker.start()

    text, is_error = await tools.call(workspace_id, "render_document", render())

    worker.join()
    assert is_error is True
    assert "the disk is full" in text
    assert text.endswith(STOP)


async def test_a_named_source_image_reaches_the_script(
    tools: ToolEndpoint, engine: Engine, studio_worker: None
) -> None:
    """The figure the call names is in IMAGES_DIR under that name."""
    workspace_id = await tools.workspace()
    name = f"{_logo_source(engine, workspace_id)}-1"

    text, is_error = await tools.call(
        workspace_id,
        "render_document",
        render(script=LOGO.format(name=name), images=[name]),
    )

    assert is_error is False, text


async def test_a_failing_script_returns_its_error_and_the_stop_rule(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """The model fixes its script from the traceback, and stops after a third failure."""
    workspace_id = await tools.workspace()

    text, images, is_error = await tools.call_content(
        workspace_id, "render_document", render(script=FAILING)
    )

    assert is_error is True
    assert images == []
    (failed,) = await _listed(tools, workspace_id)
    assert failed["status"] == "failed"
    assert "ValueError: the pricing table is empty" in text
    assert "line 2, in <module>" in text  # the traceback points into the script
    assert f"artifact_id {failed['id']}" in text
    assert "Fix the script" in text
    assert text.endswith(STOP)


async def test_a_script_that_does_not_parse_comes_back_with_its_line_and_runs_nothing(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """No version is made, and the refusal is one of the turn's three failed runs."""
    workspace_id = await tools.workspace()
    broken = render(script='title = "Brief"\nif title\n    print(title)\n')

    text, is_error = await tools.call(workspace_id, "render_document", broken)

    assert is_error is True
    assert text.startswith(
        "The script does not parse, so it was not run. Line 2: expected ':'."
    )
    assert ">    2 | if title" in text
    assert text.endswith(STOP)
    assert await _listed(tools, workspace_id) == []
    await tools.call(workspace_id, "render_document", broken)
    await tools.call(workspace_id, "render_document", broken)
    text, is_error = await tools.call(workspace_id, "render_document", render())
    assert is_error is True
    assert "3 renders failed in this request" in text


async def test_a_script_missing_its_last_bracket_renders_and_says_what_was_closed(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """The commonest slip of a small model, fixed without a failed run."""
    workspace_id = await tools.workspace()
    script = WORD.format(closing="Signed.").replace(
        'document.save(os.environ["OUTPUT_PATH"])',
        'document.save(os.environ["OUTPUT_PATH"]',
    )

    text, is_error = await tools.call(
        workspace_id, "render_document", render(script=script)
    )

    assert is_error is False, text
    assert text.splitlines()[0].startswith("Rendered artifact ")
    assert text.endswith(
        "Before running the script, SurfSense closed the ( opened on line 8 at the "
        "end of the script. Check that the result is what you meant."
    )
    (listed,) = await _listed(tools, workspace_id)
    assert listed["status"] == "ready"


async def test_after_three_failed_runs_the_next_render_is_refused_and_runs_nothing(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """Small models ignored the stop rule (one rendered 21 times in a turn): the tool enforces it."""
    workspace_id = await tools.workspace()
    failing = render(script=FAILING)
    await tools.call(workspace_id, "render_document", failing)
    await tools.call(workspace_id, "render_document", failing)
    _, is_error = await tools.call(
        workspace_id, "render_document", render(title="Cover letter")
    )
    assert is_error is False  # a success in between still counts toward the three
    await tools.call(workspace_id, "render_document", failing)

    text, is_error = await tools.call(workspace_id, "render_document", render())

    assert is_error is True
    assert (
        "3 renders failed in this request, so no more renders or revisions run until "
        "the user's next message" in text
    )
    assert len(await _listed(tools, workspace_id)) == 4


async def test_renders_called_at_once_still_fail_at_most_three_times(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """opencode runs a step's tool calls at once: four calls all passed the count before any failed."""
    workspace_id = await tools.workspace()
    failing = [render(title=f"Proposal {n}", script=FAILING) for n in range(4)]

    results = await asyncio.gather(
        *(tools.call(workspace_id, "render_document", call) for call in failing)
    )

    stops = [text for text, _ in results if "failed in this request" in text]
    assert [is_error for _, is_error in results] == [True] * 4
    assert len(stops) == 1
    assert stops[0].startswith("3 renders failed in this request")
    assert len(await _listed(tools, workspace_id)) == 3


async def test_a_render_still_running_when_the_user_writes_again_counts_toward_its_own_turn(
    tools: ToolEndpoint, studio_worker: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A user who stops a looping turn and writes again gets three fresh tries."""
    workspace_id = await tools.workspace()
    thread_id = tools.default_thread(workspace_id)
    failing = render(script=FAILING)
    waited = render_document.wait_for_outcome

    def next_message_meanwhile(*args: object, **kwargs: object) -> object:
        outcome = waited(*args, **kwargs)
        begin_turn(thread_id)
        return outcome

    with monkeypatch.context() as patch:
        patch.setattr(render_document, "wait_for_outcome", next_message_meanwhile)
        await tools.call(workspace_id, "render_document", failing)
    await tools.call(workspace_id, "render_document", failing)
    await tools.call(workspace_id, "render_document", failing)

    text, is_error = await tools.call(workspace_id, "render_document", render())

    assert is_error is False, text


async def test_a_version_that_failed_outside_its_script_is_not_blamed_on_it(
    tools: ToolEndpoint, engine: Engine
) -> None:
    """A full disk or a busy database is no reason to rewrite a script that was right."""
    workspace_id = await tools.workspace()
    worker = threading.Thread(
        target=_fail_while_holding_the_write_lock, args=(engine, 0.0), daemon=True
    )
    worker.start()

    text, is_error = await tools.call(workspace_id, "render_document", render())

    worker.join()
    (failed,) = await _listed(tools, workspace_id)
    assert is_error is True
    assert "the disk is full" in text
    assert "Fix the script" not in text
    assert f"same script again with artifact_id {failed['id']}" in text
    assert text.endswith(STOP)


async def test_a_ready_version_is_reported_though_the_database_was_busy(
    tools: ToolEndpoint,
    engine: Engine,
    studio_worker: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Another writer holding the lock past the busy wait must not hide a version that was made."""
    settled = render_document.wait_for_outcome

    def settle_then_lock(*args: object) -> object:
        outcome = settled(*args)
        held = threading.Event()
        threading.Thread(
            target=_hold_the_write_lock, args=(engine, held, 6.0), daemon=True
        ).start()
        held.wait(10)
        return outcome

    monkeypatch.setattr(render_document, "wait_for_outcome", settle_then_lock)
    workspace_id = await tools.workspace()

    text, is_error = await tools.call(workspace_id, "render_document", render())

    assert is_error is False, text
    assert text.startswith("Rendered artifact ")
    assert "Halvorsen Freight" in text


def _hold_the_write_lock(engine: Engine, held: threading.Event, seconds: float) -> None:
    """Hold the write lock past SQLite's 5 s busy wait (shared.db)."""
    with create_session_factory(engine)() as session:
        session.execute(select(1))
        held.set()
        time.sleep(seconds)
        session.commit()


async def test_a_render_still_running_at_the_limit_says_where_it_will_appear(
    tools: ToolEndpoint, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Studio may be busy with other jobs; the model must not render it again."""
    monkeypatch.setattr(render_document, "WAIT_SECONDS", 0.5)
    workspace_id = await tools.workspace()

    text, is_error = await tools.call(workspace_id, "render_document", render())

    assert is_error is False
    (pending,) = await _listed(tools, workspace_id)
    assert pending["status"] == "pending"
    assert f"artifact {pending['id']}" in text
    assert "appears in Studio when it is ready" in text


async def test_a_queued_render_still_says_what_the_check_fixed(
    tools: ToolEndpoint, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The script stored is the fixed one, so the model must hear of it either way."""
    monkeypatch.setattr(render_document, "WAIT_SECONDS", 0.5)
    workspace_id = await tools.workspace()
    script = WORD.format(closing="Signed.").removesuffix(")\n")

    text, is_error = await tools.call(
        workspace_id, "render_document", render(script=script)
    )

    assert is_error is False
    assert text.startswith("Queued artifact ")
    assert "do not render it again." in text
    assert text.endswith(
        "Before running the script, SurfSense closed the ( opened on line 8 at the "
        "end of the script. Check that the result is what you meant."
    )


@pytest.mark.parametrize(
    ("arguments", "says"),
    [
        ({"title": "", "format": "docx", "script": "x"}, "title"),
        (
            {"title": "Proposal", "format": "odt", "script": "x"},
            "docx, pdf, pptx or xlsx",
        ),
        ({"title": "Proposal", "format": "docx"}, "script"),
        (
            {"title": "Proposal", "format": "docx", "script": "x", "artifact_id": "1"},
            "artifact_id",
        ),
        (
            {"title": "Proposal", "format": "docx", "script": "x", "images": "7-1"},
            "images",
        ),
    ],
)
async def test_a_render_missing_what_it_needs_says_what(
    tools: ToolEndpoint, arguments: dict, says: str
) -> None:
    """A refusal names the argument to fix, and nothing is made."""
    workspace_id = await tools.workspace()

    text, is_error = await tools.call(workspace_id, "render_document", arguments)

    assert is_error is True
    assert says in text
    assert await _listed(tools, workspace_id) == []


async def test_optional_arguments_sent_as_null_are_left_out(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """Many models fill every optional field, with null where they mean none."""
    workspace_id = await tools.workspace()

    text, is_error = await tools.call(
        workspace_id, "render_document", render(artifact_id=None, images=None)
    )

    assert is_error is False, text
    assert text.startswith("Rendered artifact ")


async def test_a_render_cannot_continue_another_workspaces_document(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """A workspace's tools edit that workspace's documents only."""
    workspace_id, elsewhere = await tools.workspace(), await tools.workspace()
    other, _ = await tools.call(elsewhere, "render_document", render())

    text, is_error = await tools.call(
        workspace_id, "render_document", render(artifact_id=_artifact_id(other))
    )

    assert is_error is True
    assert "no artifact" in text
    assert await _listed(tools, workspace_id) == []


async def test_a_render_naming_an_image_no_source_has_is_refused(
    tools: ToolEndpoint,
) -> None:
    """A script can only be handed images the workspace's sources hold."""
    workspace_id = await tools.workspace()

    text, is_error = await tools.call(
        workspace_id, "render_document", render(images=["999-1"])
    )

    assert is_error is True
    assert '"999-1"' in text


async def test_reading_any_version_returns_the_newest_script(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """An edit starts from the newest version, whichever one the model remembers."""
    workspace_id = await tools.workspace()
    first, _ = await tools.call(workspace_id, "render_document", render())
    first_id = _artifact_id(first)
    newest_script = WORD.format(closing="Kind regards.")
    second, _ = await tools.call(
        workspace_id,
        "render_document",
        render(script=newest_script, artifact_id=first_id),
    )

    text, is_error = await tools.call(
        workspace_id, "read_document", {"artifact_id": first_id}
    )

    assert is_error is False, text
    second_id = _artifact_id(second)
    assert f"version 2, artifact {second_id}" in text
    assert "Word document" in text
    assert newest_script in text
    lines = newest_script.count("\n")
    assert f"lines 1-{lines} of {lines}" in text
    assert "offset" not in text


# opencode cuts a tool result past either and keeps the whole in a folder every
# workspace's agent can read (its Truncate).
OPENCODE_MAX_LINES = 2000
OPENCODE_MAX_BYTES = 50 * 1024
_PAGE = re.compile(r"Script, lines ([0-9]+)-([0-9]+) of ([0-9]+):\n")
# After the page's own last newline, a blank line and where the next page starts.
_NEXT = re.compile(r"(?<=\n)\nThe script goes on .* offset ([0-9]+) .*\Z", re.DOTALL)


async def _read_in_pages(
    tools: ToolEndpoint, workspace_id: int, artifact_id: int
) -> tuple[str, list[str]]:
    """The script, put back together from every page the model would read; and the pages."""
    pages: list[str] = []
    script = ""
    arguments: dict[str, object] = {"artifact_id": artifact_id}
    while True:
        text, is_error = await tools.call(workspace_id, "read_document", arguments)
        assert is_error is False, text
        pages.append(text)
        first, last, total = map(int, _PAGE.search(text).groups())
        assert first == arguments.get("offset", 1)
        body = text[_PAGE.search(text).end() :]
        following = _NEXT.search(body)
        if following is None:
            assert last == total
            return script + body, pages
        assert int(following[1]) == last + 1
        script += body[: following.start()]
        arguments = {"artifact_id": artifact_id, "offset": last + 1}


@pytest.mark.parametrize(
    "padding",
    [
        pytest.param([f"# note {n}\n" for n in range(2500)], id="many-lines"),
        pytest.param([f"# {'x' * 300}\n" for _ in range(400)], id="long-lines"),
    ],
)
async def test_a_long_script_is_read_in_pages_opencode_keeps_whole(
    tools: ToolEndpoint, studio_worker: None, padding: list[str]
) -> None:
    """Each page stays under opencode's cut, and the pages make up the script exactly."""
    workspace_id = await tools.workspace()
    script = WORD.format(closing="Signed.") + "".join(padding)
    rendered, _ = await tools.call(
        workspace_id, "render_document", render(script=script)
    )

    read, pages = await _read_in_pages(tools, workspace_id, _artifact_id(rendered))

    assert read == script
    assert len(pages) > 1
    for page in pages:
        assert page.count("\n") < OPENCODE_MAX_LINES
        assert len(page.encode()) < OPENCODE_MAX_BYTES
        assert "Its newest is version 1" in page
    assert "surfsense_read_document" in pages[0]


@pytest.mark.parametrize("offset", [0, 99, "2", True])
async def test_reading_from_a_line_the_script_does_not_have_is_refused(
    tools: ToolEndpoint, studio_worker: None, offset: object
) -> None:
    """The model learns which offsets there are rather than reading nothing."""
    workspace_id = await tools.workspace()
    rendered, _ = await tools.call(workspace_id, "render_document", render())

    text, is_error = await tools.call(
        workspace_id,
        "read_document",
        {"artifact_id": _artifact_id(rendered), "offset": offset},
    )

    assert is_error is True
    lines = WORD.format(closing="Signed.").count("\n")
    assert f"from 1 to {lines}" in text


async def test_an_offset_sent_as_null_reads_from_the_top(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """Null is how many models leave an optional field out."""
    workspace_id = await tools.workspace()
    rendered, _ = await tools.call(workspace_id, "render_document", render())

    text, is_error = await tools.call(
        workspace_id,
        "read_document",
        {"artifact_id": _artifact_id(rendered), "offset": None},
    )

    assert is_error is False, text
    assert WORD.format(closing="Signed.") in text


async def test_reading_a_document_studio_drafted_says_it_has_no_script(
    tools: ToolEndpoint, engine: Engine
) -> None:
    """Studio's own buttons keep no script, so there is nothing to edit here."""
    workspace_id = await tools.workspace()
    with create_session_factory(engine)() as session:
        document = Document(
            workspace_id=workspace_id,
            title="Word",
            document_type=DocumentType.ARTIFACT,
            status=DocumentStatus.READY,
        )
        session.add(document)
        session.flush()
        drafted = Artifact(
            document_id=document.id, workspace_id=workspace_id, format="docx"
        )
        session.add(drafted)
        session.commit()
        drafted_id = drafted.id

    text, is_error = await tools.call(
        workspace_id, "read_document", {"artifact_id": drafted_id}
    )

    assert is_error is True
    assert "no script" in text


async def test_a_document_studio_drafted_in_markdown_cannot_be_continued_here(
    tools: ToolEndpoint, engine: Engine, studio_worker: None
) -> None:
    """Studio's Markdown is Refine's to rewrite; a script written blind would join its versions."""
    workspace_id = await tools.workspace()
    with create_session_factory(engine)() as session:
        document = Document(
            workspace_id=workspace_id,
            title="Report",
            document_type=DocumentType.ARTIFACT,
            status=DocumentStatus.READY,
        )
        session.add(document)
        session.flush()
        drafted_in_studio = Artifact(
            document_id=document.id, workspace_id=workspace_id, format="docx"
        )
        session.add(drafted_in_studio)
        session.flush()
        drafted_in_studio.artifact_metadata = {
            "spec": DocumentSpec(
                "markdown", "# Report\n\nText.", "docx", ()
            ).as_metadata(),
            "version": ArtifactVersion(drafted_in_studio.id, 1, None).as_metadata(),
            RECIPE_KEY: drafted(),
            "source_document_ids": [],
            "prompt": None,
        }
        session.commit()
        drafted_id = drafted_in_studio.id

    text, is_error = await tools.call(
        workspace_id, "render_document", render(artifact_id=drafted_id)
    )

    assert is_error is True, text
    assert "made in Studio: refine it there, or make a new document" in text
    assert [a["id"] for a in await _listed(tools, workspace_id)] == [drafted_id]


async def test_reading_another_workspaces_document_is_refused(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """Another workspace is someone else's research."""
    workspace_id, elsewhere = await tools.workspace(), await tools.workspace()
    other, _ = await tools.call(elsewhere, "render_document", render())

    text, is_error = await tools.call(
        workspace_id, "read_document", {"artifact_id": _artifact_id(other)}
    )

    assert is_error is True
    assert "Client proposal" not in text


async def test_a_sources_images_are_listed_with_their_captions_and_sizes(
    tools: ToolEndpoint, engine: Engine
) -> None:
    """The model picks an image by its caption and page, and places it by name."""
    workspace_id = await tools.workspace()
    report = _report_source(engine, workspace_id)

    text, is_error = await tools.call(
        workspace_id, "list_images", {"source_ids": [report]}
    )

    assert is_error is False, text
    assert (
        f'- {report}-1: 1200x800 px, page 3, caption "Figure 2. Yearly costs"' in text
    )
    assert f"- {report}-2: 1200x800 px, page 5, no caption" in text


async def test_listed_images_are_copied_with_the_write_lock_free(
    tools: ToolEndpoint, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A report can have hundreds of figures; Studio and the API must not wait on their copies."""
    workspace_id = await tools.workspace()
    report = _report_source(engine, workspace_id)
    others_could_write: list[bool] = []
    show = list_images.show_figure

    def show_while_another_writes(*args: object) -> str:
        other = sqlite3.connect(
            get_storage_settings().database_path, timeout=0.1, isolation_level=None
        )
        try:
            other.execute("BEGIN IMMEDIATE")
            other.execute("ROLLBACK")
            others_could_write.append(True)
        except sqlite3.OperationalError:
            others_could_write.append(False)
        finally:
            other.close()
        return show(*args)

    monkeypatch.setattr(list_images, "show_figure", show_while_another_writes)

    text, is_error = await tools.call(
        workspace_id, "list_images", {"source_ids": [report]}
    )

    assert is_error is False, text
    assert others_could_write == [True, True]
    assert f"at sources/figures/{report}-2.png" in text


async def test_an_image_whose_path_just_fits_is_copied_where_long_paths_are_off(
    tools: ToolEndpoint,
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
) -> None:
    """The copy is written beside the image first, under a name no longer than the image's."""
    storage = get_storage_settings()
    workspace_id = await tools.workspace()
    figures = tools.folder(workspace_id) / "sources" / "figures"
    # As deep as `figures/` may be made: CreateDirectory leaves 12 for an 8.3 name.
    padding = MAX_PATH - 12 - len(str(figures)) - 1
    monkeypatch.setattr(storage, "data_dir", storage.data_dir / ("d" * padding))
    report = _report_source(engine, workspace_id)
    copied = tools.folder(workspace_id) / "sources" / "figures" / f"{report}-1.png"
    assert len(str(copied.parent)) == MAX_PATH - 12
    # Only now: the source's own figure index is a character longer than the copy.
    long_paths_off: list[str] = request.getfixturevalue("long_paths_off")

    text, is_error = await tools.call(
        workspace_id, "list_images", {"source_ids": [report]}
    )

    assert is_error is False, text
    assert copied.is_file()
    assert long_paths_off == []


async def test_an_image_too_deep_to_copy_is_still_listed_by_the_name_scripts_use(
    tools: ToolEndpoint, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A script places it by name from IMAGES_DIR; only the copy to look at is missing."""
    storage = get_storage_settings()
    workspace_id = await tools.workspace()
    figures = tools.folder(workspace_id) / "sources" / "figures"
    padding = MAX_PATH - len(str(figures))
    monkeypatch.setattr(storage, "data_dir", storage.data_dir / ("d" * padding))
    report = _report_source(engine, workspace_id)

    text, is_error = await tools.call(
        workspace_id, "list_images", {"source_ids": [report]}
    )

    assert is_error is False, text
    assert f"- {report}-1: 1200x800 px, page 3" in text
    assert "no copy to open: SurfSense's data folder is too deep" in text


async def test_a_listed_image_can_be_opened_from_the_sources_folder(
    tools: ToolEndpoint, engine: Engine
) -> None:
    """The agent looks at a chart, to read its values, before it draws a new one."""
    workspace_id = await tools.workspace()
    report = _report_source(engine, workspace_id)
    storage = get_storage_settings()

    text, _ = await tools.call(workspace_id, "list_images", {"source_ids": [report]})

    kept = figures_dir(storage.document_dir(workspace_id, report))
    shown = tools.folder(workspace_id) / "sources" / "figures"
    for n in (1, 2):
        assert f"sources/figures/{report}-{n}.png" in text
        copied = (shown / f"{report}-{n}.png").read_bytes()
        assert copied == (kept / f"{n}.png").read_bytes()


async def test_an_image_source_is_its_own_image(
    tools: ToolEndpoint, engine: Engine
) -> None:
    """A logo uploaded as a source is the one image it holds."""
    workspace_id = await tools.workspace()
    logo = _logo_source(engine, workspace_id)

    text, _ = await tools.call(workspace_id, "list_images", {"source_ids": [logo]})

    assert f"- {logo}-1: 40x20 px" in text


async def test_a_source_ingested_before_images_were_kept_says_they_are_coming(
    tools: ToolEndpoint, engine: Engine
) -> None:
    """The figures-only pass is queued once, and the model is told to ask again."""
    workspace_id = await tools.workspace()
    older = _source(engine, workspace_id)
    folder = get_storage_settings().document_dir(workspace_id, older)
    folder.mkdir(parents=True)
    Image.new("RGB", (40, 20), "red").save(folder / "Logo.png")

    text, is_error = await tools.call(
        workspace_id, "list_images", {"source_ids": [older]}
    )

    assert is_error is False
    assert f"Source {older}" in text
    assert "being extracted" in text
    assert [task.args for task in ingest_queue.pending()] == [(older,)]


async def test_listing_says_which_sources_have_no_images_or_are_not_here(
    tools: ToolEndpoint, engine: Engine
) -> None:
    """Each source the call names gets an answer, so none is mistaken for empty."""
    workspace_id, elsewhere = await tools.workspace(), await tools.workspace()
    note = _source(engine, workspace_id, document_type=DocumentType.NOTE)
    foreign = _logo_source(engine, elsewhere)

    text, is_error = await tools.call(
        workspace_id, "list_images", {"source_ids": [note]}
    )
    theirs, refused = await tools.call(
        workspace_id, "list_images", {"source_ids": [note, foreign]}
    )

    assert is_error is False
    assert f"Source {note}" in text and "no images" in text
    # Another workspace's source is never among this thread's.
    assert refused is True
    assert f"Source {foreign} is not selected" in theirs
    assert f"{foreign}-1" not in theirs
    shown = tools.folder(workspace_id) / "sources"
    assert not (shown / "figures").exists()


async def test_listing_without_sources_says_what_to_name(tools: ToolEndpoint) -> None:
    """A small model may leave the argument out; the refusal says how to fill it."""
    workspace_id = await tools.workspace()

    text, is_error = await tools.call(workspace_id, "list_images", {})

    assert is_error is True
    assert "sources/" in text


async def test_a_preview_that_breaks_still_reports_the_ready_version(
    tools: ToolEndpoint, studio_worker: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The version is made; an error result would send the model to make it again."""

    def broken(_artifact: Artifact, _folder: Path, time_left: float) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(version_pages, "previews_for", broken)
    workspace_id = await tools.workspace()

    text, is_error = await tools.call(workspace_id, "render_document", render())

    assert is_error is False
    assert text.startswith("Rendered artifact ")
    assert "No page previews: drawing them failed." in text


def _studio_document(engine: Engine, workspace_id: int) -> tuple[int, int]:
    """A Word document Studio drafted as a script, and its Refine still pending."""
    with create_session_factory(engine)() as session:
        first = create_script_document(
            session,
            session.get(Workspace, workspace_id),
            title="Client proposal",
            format="docx",
            script=WORD.format(closing="Signed."),
            base_artifact_id=None,
            image_names=[],
        )
        first.document.status = DocumentStatus.READY  # as its run left it
        first.artifact_metadata = {**first.artifact_metadata, RECIPE_KEY: drafted()}
        session.commit()
        # As the refine route leaves it: pending, its rewrite not written yet.
        refining = create_refine_version(session, first.id, "Shorter")
        return first.id, refining.id


@pytest.mark.parametrize("named", [0, 1], ids=["draft", "pending refine"])
async def test_reading_a_document_studio_made_says_to_refine_it_there(
    tools: ToolEndpoint, engine: Engine, named: int
) -> None:
    """07, decision 8: Studio's documents stay in Studio, whichever version is named."""
    workspace_id = await tools.workspace()
    artifact_id = _studio_document(engine, workspace_id)[named]

    text, is_error = await tools.call(
        workspace_id, "read_document", {"artifact_id": artifact_id}
    )

    assert is_error is True
    assert "made in Studio: refine it there, or make a new document" in text
    assert "no script" not in text


async def test_a_render_cannot_continue_a_document_studio_made(
    tools: ToolEndpoint, engine: Engine
) -> None:
    """The render says where the document is edited, and makes no version."""
    workspace_id = await tools.workspace()
    draft_id, _ = _studio_document(engine, workspace_id)
    listed = len(await _listed(tools, workspace_id))

    text, is_error = await tools.call(
        workspace_id, "render_document", render(artifact_id=draft_id)
    )

    assert is_error is True
    assert "made in Studio: refine it there, or make a new document" in text
    assert len(await _listed(tools, workspace_id)) == listed


async def test_reading_the_agents_version_skips_a_newer_one_studio_made(
    tools: ToolEndpoint, engine: Engine
) -> None:
    """Before 07's decision 8 held, the agent could continue Studio's draft, so one
    lineage holds both; the newest the agent may continue is its own."""
    workspace_id = await tools.workspace()
    draft_id, refining_id = _studio_document(engine, workspace_id)
    agents_script = WORD.format(closing="Kind regards.")
    with create_session_factory(engine)() as session:
        agents = create_script_document(
            session,
            session.get(Workspace, workspace_id),
            title="Client proposal",
            format="docx",
            script=agents_script,
            base_artifact_id=None,
            image_names=[],
        )
        # As a render naming the draft left it, before the refusal.
        agents.artifact_metadata = {
            **agents.artifact_metadata,
            "version": ArtifactVersion(draft_id, 3, draft_id).as_metadata(),
        }
        agents_id = agents.id
        # Studio's refine, rewritten as a script and run after the agent's version.
        refined = session.get(Artifact, refining_id)
        refined.artifact_metadata = {
            **refined.artifact_metadata,
            "spec": DocumentSpec(
                "python", WORD.format(closing="Shorter."), "docx", ()
            ).as_metadata(),
            "version": ArtifactVersion(draft_id, 4, draft_id).as_metadata(),
        }
        session.commit()

    text, is_error = await tools.call(
        workspace_id, "read_document", {"artifact_id": agents_id}
    )

    assert is_error is False, text
    assert f"Its newest is version 3, artifact {agents_id}" in text
    assert agents_script in text
    assert "Shorter." not in text


async def test_refusals_to_continue_studios_document_leave_a_new_one_free_to_render(
    tools: ToolEndpoint, engine: Engine, studio_worker: None
) -> None:
    """The refusal says to make a new document: neither the three-failures stop
    nor the same-title guard may then stand in the way."""
    workspace_id = await tools.workspace()
    draft_id, _ = _studio_document(engine, workspace_id)
    for _ in range(3):
        refused, _ = await tools.call(
            workspace_id, "render_document", render(artifact_id=draft_id)
        )
        assert "made in Studio" in refused

    text, is_error = await tools.call(workspace_id, "render_document", render())

    assert is_error is False, text
    assert text.startswith("Rendered artifact ")


async def test_with_office_support_word_previews_are_drawn_by_libreoffice(
    tools: ToolEndpoint, studio_worker: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No desktop app is needed, and the result names the renderer instead of the viewer's gaps."""
    office = office_on(monkeypatch, pages=6)
    workspace_id = await tools.workspace()

    text, images, is_error = await tools.call_content(
        workspace_id, "render_document", render()
    )

    assert is_error is False, text
    assert len(images) == 4
    assert "in order: page 1, page 2, page 3, page 4." in text
    assert "Drawn by LibreOffice 26.8.1" in text
    assert "headers and footers included" in text
    assert "SurfSense's Word viewer" not in text
    ((suffix, handed),) = office.read
    assert suffix == ".docx"
    assert handed.startswith(b"PK")


async def test_when_libreoffice_fails_the_desktop_app_is_tried_and_both_reasons_given(
    tools: ToolEndpoint, studio_worker: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Today's path stays the fallback: with no desktop app either, the model learns both."""
    office_on(monkeypatch, failure="LibreOffice was busy with another file.")
    workspace_id = await tools.workspace()

    text, images, is_error = await tools.call_content(
        workspace_id, "render_document", render()
    )

    assert is_error is False, text
    assert images == []
    assert (
        "No page previews: LibreOffice was busy with another file. Word pages are "
        "drawn by the SurfSense desktop app"
    ) in text


WORKBOOK = """\
import os
import xlsxwriter

book = xlsxwriter.Workbook(os.environ["OUTPUT_PATH"])
sheet = book.add_worksheet("Costs")
sheet.write_row(0, 0, ["Item", "Cost"])
sheet.write_row(1, 0, ["Pilot", 100])
sheet.write_row(2, 0, ["Rollout", 200])
sheet.write(3, 0, "Total")
sheet.write_formula(3, 1, "=SUM(B2:B3)")
book.close()
"""


async def test_a_recalculated_workbook_says_its_values_are_real(
    tools: ToolEndpoint, studio_worker: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The summary shows the total, and the model is told it can trust it."""
    office_on(monkeypatch, values={"Costs": {"B4": 300}})
    workspace_id = await tools.workspace()

    text, is_error = await tools.call(
        workspace_id,
        "render_document",
        render(title="Costs", format="xlsx", script=WORKBOOK),
    )

    assert is_error is False, text
    assert "Total | 300" in text
    assert (
        "LibreOffice 26.8.1 recalculated the workbook: the summary and Studio show "
        "the values of 1 formula, saved in the file"
    ) in text


async def test_a_workbook_rendered_without_office_support_says_its_values_are_not_recalculated(
    tools: ToolEndpoint, studio_worker: None
) -> None:
    """xlsxwriter cached 0 for the total; the model must not read that as the answer."""
    workspace_id = await tools.workspace()

    text, is_error = await tools.call(
        workspace_id,
        "render_document",
        render(title="Costs", format="xlsx", script=WORKBOOK),
    )

    assert is_error is False, text
    assert "Total | =SUM(B2:B3)" in text
    assert (
        "Values not recalculated: Office support is off. Studio and the summary "
        "show what the script saved for 1 formula"
    ) in text
