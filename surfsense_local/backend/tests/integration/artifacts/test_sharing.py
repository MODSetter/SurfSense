"""A public link to one artifact generation, and everything it must not expose."""

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from urllib.parse import unquote, urljoin

import pytest
from httpx import AsyncClient
from PIL import Image, PngImagePlugin
from sqlalchemy import Engine, func, select

from modules.artifacts.models import Artifact, ArtifactFile, ArtifactFileRole
from modules.artifacts.sharing.models import ArtifactShare
from modules.documents.models import Document, DocumentStatus, DocumentType
from modules.workspaces.models import Workspace
from shared.db import create_session_factory

pytestmark = pytest.mark.integration

PDF = b"%PDF-1.4 shared artifact"
IMAGE = b"\x89PNG\r\n\x1a\nshared"
HTML = b"<script>alert('artifact')</script>"

MakeArtifact = Callable[..., int]


@pytest.fixture
def make_artifact(engine: Engine, data_dir: Path) -> MakeArtifact:
    """An artifact row, its document and any files, written to a fresh workspace."""

    def make(
        *,
        title: str = "AWS AIF-C01 Cheat Sheet",
        format: str = "summary",
        content: str | None = "# Heading\n\nBody",
        status: DocumentStatus = DocumentStatus.READY,
        metadata: dict | None = None,
        files: tuple[tuple[ArtifactFileRole, bytes, str, str], ...] = (),
    ) -> int:
        with create_session_factory(engine)() as session:
            workspace = Workspace(name="AWS Exam Prep")
            session.add(workspace)
            session.flush()
            document = Document(
                workspace_id=workspace.id,
                title=title,
                document_type=DocumentType.ARTIFACT,
                status=status,
                content=content,
            )
            session.add(document)
            session.flush()
            artifact = Artifact(
                document_id=document.id,
                workspace_id=workspace.id,
                format=format,
                artifact_metadata=metadata or {},
            )
            session.add(artifact)
            session.flush()
            for role, payload, mime, original in files:
                key = (
                    f"data/workspaces/{workspace.id}/artifacts/"
                    f"{artifact.id}/{role.value}"
                )
                path = data_dir / key
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(payload)
                session.add(
                    ArtifactFile(
                        artifact_id=artifact.id,
                        role=role,
                        storage_key=key,
                        original_filename=original,
                        mime_type=mime,
                        size_bytes=len(payload),
                        checksum_sha256=hashlib.sha256(payload).hexdigest(),
                    )
                )
            session.commit()
            return artifact.id

    return make


async def share(client: AsyncClient, artifact_id: int, **body: object) -> dict:
    """Share an artifact, asserting the link was created."""
    response = await client.post(f"/artifacts/{artifact_id}/share", json=body or None)
    assert response.status_code == 200, response.text
    state = response.json()
    assert state["created_at"]
    return state


async def test_sharing_is_off_until_asked(client: AsyncClient, make_artifact) -> None:
    """A fresh artifact has no link until the user asks."""
    artifact_id = make_artifact()

    state = (await client.get(f"/artifacts/{artifact_id}/share")).json()

    assert state == {
        "shared": False,
        "token": None,
        "path": None,
        "created_at": None,
        "expires_at": None,
    }


async def test_a_share_is_unguessable_and_readable_without_an_account(
    client: AsyncClient, make_artifact
) -> None:
    """The token is random, not an id, and the page opens without a session."""
    artifact_id = make_artifact(content="# AWS AIF-C01\n\nExam domains.")
    state = await share(client, artifact_id)

    token = state["token"]
    assert state["shared"] is True
    assert state["path"] == f"/notebook/{token}"
    assert len(token) >= 32
    assert token != str(artifact_id)

    page = await client.get(state["path"])
    assert page.status_code == 200
    assert page.headers["content-type"].startswith("text/html")
    assert "<h1>AWS AIF-C01 Cheat Sheet</h1>" in page.text
    assert "<h1>AWS AIF-C01</h1>" in page.text
    assert "Exam domains." in page.text


async def test_a_body_title_matching_the_artifact_is_not_printed_twice(
    client: AsyncClient, make_artifact
) -> None:
    """The page's own heading stands in for the body's matching H1."""
    artifact_id = make_artifact(
        title="AWS AIF-C01 Cheat Sheet",
        content="# AWS AIF-C01 Cheat Sheet\n\n## Domains\n\nExam domains.",
    )
    state = await share(client, artifact_id)

    page = (await client.get(state["path"])).text

    assert page.count("<h1>") == 1
    assert "<h2>Domains</h2>" in page
    assert "Exam domains." in page


async def test_the_public_body_carries_no_private_identity(
    client: AsyncClient, make_artifact
) -> None:
    """The JSON exposes the artifact only, never ids, paths or filenames."""
    artifact_id = make_artifact(
        content="Only the artifact body.",
        files=(
            (
                ArtifactFileRole.PRIMARY,
                PDF,
                "application/pdf",
                "private-local-name.pdf",
            ),
        ),
    )
    state = await share(client, artifact_id)

    response = await client.get(f"/public/notebooks/{state['token']}")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"
    body = response.json()
    assert set(body) == {"title", "format", "content", "files", "shared_at"}
    assert body["title"] == "AWS AIF-C01 Cheat Sheet"
    assert body["format"] == "summary"
    assert body["content"] == "Only the artifact body."
    assert body["files"] == [
        {"role": "primary", "mime_type": "application/pdf", "size_bytes": len(PDF)}
    ]
    text = response.text
    for private in (
        "private-local-name",
        "storage_key",
        "artifact_id",
        "document_id",
        "workspace_id",
        "source_document_ids",
        "prompt",
        "original_filename",
    ):
        assert private not in text
    assert f'"id":{artifact_id}' not in text
    assert f'"artifact_id":{artifact_id}' not in text


async def test_markdown_is_rendered_but_script_is_escaped(
    client: AsyncClient, make_artifact
) -> None:
    """Markdown renders; raw HTML in the body or title cannot run."""
    artifact_id = make_artifact(
        title="<script>alert('title')</script>",
        content=(
            "# Heading\n\n<script>alert('body')</script>\n\n"
            "[bad](javascript:alert('link'))"
        ),
    )
    state = await share(client, artifact_id)

    page = (await client.get(state["path"])).text

    assert "<h1>Heading</h1>" in page
    assert "&lt;script&gt;alert(" in page
    assert "<script>alert('body')</script>" not in page
    assert "<script>alert('title')</script>" not in page
    assert 'href="javascript:' not in page


async def test_tables_and_strikethrough_render_as_the_app_shows_them(
    client: AsyncClient, make_artifact
) -> None:
    """A summary's table reaches a reader as a table, not as its pipes."""
    artifact_id = make_artifact(
        content="| Domain | Weight |\n|---|---|\n| Basics | ~~25%~~ 20% |",
    )
    state = await share(client, artifact_id)

    page = (await client.get(state["path"])).text

    assert "<th>Domain</th>" in page
    assert "<td><s>25%</s> 20%</td>" in page


async def test_revocation_is_idempotent_and_stops_both_reads(
    client: AsyncClient, make_artifact
) -> None:
    """Stopping twice is harmless and both public reads answer 404."""
    artifact_id = make_artifact()
    state = await share(client, artifact_id)

    first = await client.delete(f"/artifacts/{artifact_id}/share")
    second = await client.delete(f"/artifacts/{artifact_id}/share")

    assert first.status_code == 204
    assert second.status_code == 204
    assert (await client.get(state["path"])).status_code == 404
    revoked = await client.get(f"/public/notebooks/{state['token']}")
    unknown = await client.get("/public/notebooks/not-a-real-token")
    assert revoked.status_code == 404
    assert revoked.json() == unknown.json() == {"detail": "not found"}
    assert (await client.get(f"/artifacts/{artifact_id}/share")).json()[
        "shared"
    ] is False


async def test_resharing_rotates_the_token_and_kills_the_old_one(
    client: AsyncClient, make_artifact
) -> None:
    """Asking again mints a new token and the previous link dies."""
    artifact_id = make_artifact()
    first = await share(client, artifact_id)
    second = await share(client, artifact_id)

    assert first["token"] != second["token"]
    assert (await client.get(first["path"])).status_code == 404
    assert (await client.get(second["path"])).status_code == 200


async def test_regenerating_stops_the_old_link_instead_of_serving_new_bytes(
    client: AsyncClient, engine: Engine, make_artifact
) -> None:
    """A new generation makes the old link 404 rather than serve different bytes."""
    artifact_id = make_artifact()
    state = await share(client, artifact_id)
    with create_session_factory(engine)() as session:
        artifact = session.get(Artifact, artifact_id)
        artifact.generation += 1
        session.commit()

    assert (await client.get(state["path"])).status_code == 404
    assert (await client.get(f"/public/notebooks/{state['token']}")).status_code == 404
    assert (await client.get(f"/artifacts/{artifact_id}/share")).json()[
        "shared"
    ] is False

    renewed = await share(client, artifact_id)
    assert renewed["token"] != state["token"]
    assert (await client.get(renewed["path"])).status_code == 200


async def test_an_expired_link_is_gone(
    client: AsyncClient, engine: Engine, make_artifact
) -> None:
    """A link past its expiry answers 404 and reads as unshared."""
    artifact_id = make_artifact()
    state = await share(client, artifact_id, expires_in_days=1)
    with create_session_factory(engine)() as session:
        row = session.scalar(
            select(ArtifactShare).where(ArtifactShare.artifact_id == artifact_id)
        )
        row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        session.commit()

    assert (await client.get(state["path"])).status_code == 404
    assert (await client.get(f"/artifacts/{artifact_id}/share")).json()[
        "shared"
    ] is False


async def test_a_lifetime_must_be_a_positive_number_of_days(
    client: AsyncClient, make_artifact
) -> None:
    """An expiry of zero days is refused at the schema."""
    artifact_id = make_artifact()

    response = await client.post(
        f"/artifacts/{artifact_id}/share", json={"expires_in_days": 0}
    )

    assert response.status_code == 422


async def test_an_unready_artifact_cannot_be_shared(
    client: AsyncClient, make_artifact
) -> None:
    """A version still being made cannot be shared."""
    artifact_id = make_artifact(status=DocumentStatus.PROCESSING)

    response = await client.post(f"/artifacts/{artifact_id}/share")

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "artifact_not_ready"


async def test_a_comic_page_is_shared_through_its_comic(
    client: AsyncClient, make_artifact
) -> None:
    """A comic page is refused so the comic itself is shared."""
    artifact_id = make_artifact(format="image", metadata={"comic_page": True})

    response = await client.post(f"/artifacts/{artifact_id}/share")

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "comic_page_not_shareable"


async def test_the_public_file_route_serves_only_this_artifacts_roles(
    client: AsyncClient, make_artifact
) -> None:
    """A token reaches its own artifact's file, never another artifact's."""
    shared_id = make_artifact(
        files=(
            (
                ArtifactFileRole.PRIMARY,
                PDF,
                "application/pdf",
                "aws.pdf",
            ),
        )
    )
    other_id = make_artifact(
        files=(
            (
                ArtifactFileRole.PRIMARY,
                IMAGE,
                "image/png",
                "other.png",
            ),
        )
    )
    state = await share(client, shared_id)
    other_state = await share(client, other_id)
    base = f"/public/notebooks/{state['token']}/files"
    other_base = f"/public/notebooks/{other_state['token']}/files"

    served = await client.get(f"{base}/primary")

    assert served.status_code == 200
    assert served.content == PDF
    assert served.headers["content-type"] == "application/pdf"
    assert served.headers["cache-control"] == "no-store"
    assert (await client.get(f"{base}/preview")).status_code == 404
    assert (await client.get(f"{other_base}/primary")).content == IMAGE
    assert (await client.get(f"{other_base}/preview")).status_code == 404


async def test_an_html_artifact_is_a_download_never_inline_markup(
    client: AsyncClient, make_artifact
) -> None:
    """A generated HTML file downloads and never runs on the API origin."""
    artifact_id = make_artifact(
        format="html",
        files=(
            (
                ArtifactFileRole.PRIMARY,
                HTML,
                "text/html",
                "page.html",
            ),
        ),
    )
    state = await share(client, artifact_id)

    served = await client.get(f"/public/notebooks/{state['token']}/files/primary")

    assert served.status_code == 200
    assert served.headers["content-disposition"].startswith("attachment")
    assert served.headers["x-content-type-options"] == "nosniff"
    assert served.content == HTML


async def test_the_download_name_cannot_walk_out_of_the_folder(
    client: AsyncClient, make_artifact
) -> None:
    """A title with traversal segments cannot reach the download name."""
    artifact_id = make_artifact(
        title="../../etc/passwd",
        files=(
            (
                ArtifactFileRole.PRIMARY,
                PDF,
                "application/pdf",
                "aws.pdf",
            ),
        ),
    )
    state = await share(client, artifact_id)

    served = await client.get(
        f"/public/notebooks/{state['token']}/files/primary?download=1"
    )

    disposition = served.headers["content-disposition"]
    assert disposition.startswith("attachment")
    assert "/" not in disposition.split("filename=")[-1]
    assert ".." not in disposition


async def test_the_page_carries_security_headers(
    client: AsyncClient, make_artifact
) -> None:
    """The page sends no-store, no-referrer, nosniff and a script-free CSP."""
    artifact_id = make_artifact()
    state = await share(client, artifact_id)

    page = await client.get(state["path"])

    assert page.headers["cache-control"] == "no-store"
    assert page.headers["referrer-policy"] == "no-referrer"
    assert page.headers["x-content-type-options"] == "nosniff"
    policy = page.headers["content-security-policy"]
    assert "default-src 'none'" in policy
    assert "script-src" not in policy
    assert "img-src 'self'" in policy


async def test_repeated_public_reads_leave_the_database_alone(
    client: AsyncClient, engine: Engine, make_artifact
) -> None:
    """Public reads never write the artifact, the share or any row."""
    artifact_id = make_artifact(
        content="# Body",
        files=(
            (
                ArtifactFileRole.PRIMARY,
                PDF,
                "application/pdf",
                "aws.pdf",
            ),
        ),
    )
    state = await share(client, artifact_id)

    with create_session_factory(engine)() as session:
        before_artifact = session.get(Artifact, artifact_id).updated_at
        before_share = session.scalar(
            select(ArtifactShare).where(ArtifactShare.artifact_id == artifact_id)
        ).updated_at
        before_counts = (
            session.scalar(select(func.count()).select_from(Artifact)),
            session.scalar(select(func.count()).select_from(Document)),
            session.scalar(select(func.count()).select_from(ArtifactShare)),
        )

    for _ in range(3):
        assert (await client.get(state["path"])).status_code == 200
        assert (
            await client.get(f"/public/notebooks/{state['token']}")
        ).status_code == 200
        assert (
            await client.get(f"/public/notebooks/{state['token']}/files/primary")
        ).status_code == 200

    with create_session_factory(engine)() as session:
        assert session.get(Artifact, artifact_id).updated_at == before_artifact
        assert (
            session.scalar(
                select(ArtifactShare).where(ArtifactShare.artifact_id == artifact_id)
            ).updated_at
            == before_share
        )
        assert (
            session.scalar(select(func.count()).select_from(Artifact)),
            session.scalar(select(func.count()).select_from(Document)),
            session.scalar(select(func.count()).select_from(ArtifactShare)),
        ) == before_counts


async def test_a_pdf_page_embeds_the_file_and_offers_a_download(
    client: AsyncClient, make_artifact
) -> None:
    """A PDF page frames the file and offers a download."""
    artifact_id = make_artifact(
        format="pdf",
        content=None,
        files=(
            (
                ArtifactFileRole.PRIMARY,
                PDF,
                "application/pdf",
                "aws.pdf",
            ),
        ),
    )
    state = await share(client, artifact_id)

    page = (await client.get(state["path"])).text

    assert f"src='../public/notebooks/{state['token']}/files/primary'" in page
    assert "?download=1" in page
    # Relative, so the same page resolves its file at the root and under /api.
    for base, prefix in (
        (f"/notebook/{state['token']}", "/public/notebooks"),
        (f"/api/notebook/{state['token']}", "/api/public/notebooks"),
    ):
        assert (
            urljoin(base, f"../public/notebooks/{state['token']}/files/primary")
            == f"{prefix}/{state['token']}/files/primary"
        )


async def test_a_flashcard_deck_renders_without_its_json_file(
    client: AsyncClient, make_artifact
) -> None:
    """A deck's cards render as text, with no JSON exposed."""
    deck = {
        "schema_version": 1,
        "title": "Deck",
        "cards": [{"front_text": "What is Bedrock?", "back_text": "Managed FM API."}],
    }
    artifact_id = make_artifact(
        format="flashcards",
        content=None,
        files=(
            (
                ArtifactFileRole.PRIMARY,
                json.dumps(deck).encode(),
                "application/json",
                "deck.json",
            ),
        ),
    )
    state = await share(client, artifact_id)

    page = (await client.get(state["path"])).text

    assert "What is Bedrock?" in page
    assert "Managed FM API." in page
    assert "front_text" not in page


DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
WORD_PRIMARY = b"PK\x03\x04 primary with the internal comments"
WORD_EXTERNAL = b"PK\x03\x04 external without the internal comments"


def revised_metadata(
    *, external: str | None = "data/external.docx", number: int = 2
) -> dict:
    """A revised copy's record: one internal comment, and its external file."""
    return {
        "revision": {
            "source_name": "policy.docx",
            "internal_comment_ids": ["1"],
            "external": {"storage_key": external} if external else None,
            "clean": None,
            "counts": {"changes": 2, "comments": 1},
        },
        "version": {"root": 1, "number": number, "parent": None},
    }


async def test_a_revised_copy_serves_the_external_file_everywhere(
    client: AsyncClient, make_artifact, data_dir: Path
) -> None:
    """The page, the JSON and the file route give the external file, never the primary."""
    external_key = "data/external.docx"
    external = data_dir / external_key
    external.parent.mkdir(parents=True, exist_ok=True)
    external.write_bytes(WORD_EXTERNAL)
    artifact_id = make_artifact(
        title="Policy",
        format="docx",
        content="## Changes\n\nOne comment was internal.",
        metadata=revised_metadata(external=external_key),
        files=((ArtifactFileRole.PRIMARY, WORD_PRIMARY, DOCX_MIME, "policy.docx"),),
    )
    state = await share(client, artifact_id)

    page = (await client.get(state["path"])).text
    body = (await client.get(f"/public/notebooks/{state['token']}")).json()
    served = await client.get(
        f"/public/notebooks/{state['token']}/files/primary?download=1"
    )

    assert served.status_code == 200
    assert served.content == WORD_EXTERNAL
    assert served.headers["content-type"] == DOCX_MIME
    assert WORD_PRIMARY not in served.content
    # The uploaded file's name stays private: the download is named from the title.
    disposition = unquote(served.headers["content-disposition"])
    assert "Policy (revised v2).docx" in disposition
    assert "policy.docx" not in disposition
    assert body["files"] == [
        {"role": "primary", "mime_type": DOCX_MIME, "size_bytes": len(WORD_EXTERNAL)}
    ]
    assert "files/primary?download=1" in page


async def test_a_revised_copy_whose_external_file_is_gone_offers_nothing(
    client: AsyncClient, make_artifact
) -> None:
    """With no external file, the primary is never a fallback: no link, no file, no entry."""
    artifact_id = make_artifact(
        title="Policy",
        format="docx",
        content="## Changes",
        metadata=revised_metadata(external=None),
        files=((ArtifactFileRole.PRIMARY, WORD_PRIMARY, DOCX_MIME, "policy.docx"),),
    )
    state = await share(client, artifact_id)

    page = (await client.get(state["path"])).text
    body = (await client.get(f"/public/notebooks/{state['token']}")).json()
    served = await client.get(f"/public/notebooks/{state['token']}/files/primary")

    assert served.status_code == 404
    assert body["files"] == []
    assert "?download=1" not in page


@pytest.mark.parametrize(
    ("format", "content"),
    [
        ("image", "A red fox in the snow"),
        ("image", "Edited: make the fox blue"),
        ("infographic", "A chart of the five exam weights"),
    ],
)
async def test_a_pictures_prompt_or_edit_is_never_public(
    client: AsyncClient, make_artifact, format: str, content: str
) -> None:
    """The body is generation input, so neither the page nor the JSON shows it."""
    artifact_id = make_artifact(
        title="Fox",
        format=format,
        content=content,
        files=((ArtifactFileRole.PRIMARY, IMAGE, "image/png", "fox.png"),),
    )
    state = await share(client, artifact_id)

    page = (await client.get(state["path"])).text
    body = (await client.get(f"/public/notebooks/{state['token']}")).json()

    assert content not in page
    assert body["content"] is None
    assert (
        await client.get(f"/public/notebooks/{state['token']}/files/primary")
    ).content == IMAGE


async def test_a_comics_page_prompts_and_panel_descriptions_are_never_public(
    client: AsyncClient, make_artifact
) -> None:
    """A comic opens as a PDF; its body, the drawing prompts, is not the page's."""
    content = (
        "## Page 1\n\nA lighthouse at dusk, watercolor.\n\nChange: make the sky stormy."
    )
    artifact_id = make_artifact(title="A comic", format="comic", content=content)
    state = await share(client, artifact_id)

    page = (await client.get(state["path"])).text
    body = (await client.get(f"/public/notebooks/{state['token']}")).json()

    assert body["content"] is None
    for private in ("lighthouse", "watercolor", "Change: make the sky stormy"):
        assert private not in page


def png_with_parameters() -> bytes:
    """A PNG as sd-server writes it: its parameters, prompt first, in a tEXt chunk."""
    buffer = BytesIO()
    info = PngImagePlugin.PngInfo()
    info.add_text("parameters", "a red fox in the snow\nSteps: 20, Sampler: Euler")
    Image.new("RGB", (8, 8), (200, 30, 30)).save(buffer, "PNG", pnginfo=info)
    return buffer.getvalue()


async def test_a_pictures_png_metadata_is_not_public(
    client: AsyncClient, engine: Engine, make_artifact, data_dir: Path
) -> None:
    """The file route drops the PNG text chunks that hold the prompt."""
    drawn = png_with_parameters()
    artifact_id = make_artifact(
        title="Fox",
        format="image",
        content=None,
        files=((ArtifactFileRole.PRIMARY, drawn, "image/png", "fox.png"),),
    )
    state = await share(client, artifact_id)

    served = await client.get(f"/public/notebooks/{state['token']}/files/primary")

    assert served.status_code == 200
    assert b"parameters" not in served.content
    assert b"a red fox" not in served.content
    for chunk in (b"tEXt", b"iTXt", b"zTXt", b"eXIf"):
        assert chunk not in served.content
    with Image.open(BytesIO(served.content)) as picture:
        assert picture.size == (8, 8)
        assert picture.getpixel((0, 0)) == (200, 30, 30)
    # The stored file keeps its bytes; only what leaves is filtered.
    with create_session_factory(engine)() as session:
        stored = session.scalar(
            select(ArtifactFile).where(ArtifactFile.artifact_id == artifact_id)
        )
    assert (data_dir / stored.storage_key).read_bytes() == drawn


async def test_a_png_without_generation_metadata_is_served_unchanged(
    client: AsyncClient, make_artifact
) -> None:
    """Dropping nothing leaves the file byte for byte as it was."""
    buffer = BytesIO()
    Image.new("RGB", (4, 4), (0, 128, 255)).save(buffer, "PNG")
    clean = buffer.getvalue()
    artifact_id = make_artifact(
        title="Blue",
        format="image",
        content=None,
        files=((ArtifactFileRole.PRIMARY, clean, "image/png", "blue.png"),),
    )
    state = await share(client, artifact_id)

    served = await client.get(f"/public/notebooks/{state['token']}/files/primary")

    assert served.content == clean
