"""The artifact as a public reader may see it: its files and its body.

A revised copy serves the external file, never the primary that holds the
internal comments. A picture's body is generation input, the prompt and after an
edit the user's own instruction, which the app never shows either.
"""

from dataclasses import dataclass
from pathlib import Path

from modules.artifacts.models import Artifact, ArtifactFileRole
from modules.artifacts.revised_copies.downloads import (
    DEFAULT_SUFFIX,
    DownloadUnavailableError,
    download_name,
    revised_download,
)
from modules.artifacts.revised_copies.revision import revision_of
from modules.artifacts.script_documents.version import version_of
from shared.config import get_storage_settings

# Their body is what was sent to draw the picture, not what it shows: an
# image's prompt, a comic's page prompts and panel descriptions.
GENERATION_INPUT_FORMATS = frozenset({"image", "infographic", "comic"})

_EXTENSION = {
    "application/pdf": ".pdf",
    "application/json": ".json",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/avif": ".avif",
    "audio/mpeg": ".mp3",
    "audio/wav": ".wav",
    "audio/ogg": ".ogg",
    "audio/mp4": ".m4a",
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "text/html": ".html",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.ms-excel.sheet.macroEnabled.12": ".xlsm",
}


def download_filename(title: str, mime_type: str) -> str:
    from pathvalidate import sanitize_filename

    stem = sanitize_filename(title, platform="universal").lstrip(".") or "artifact"
    return f"{stem}{_EXTENSION.get(mime_type, '')}"


@dataclass(frozen=True)
class PublicFile:
    """One file a public reader may fetch, with the name it is saved under."""

    role: ArtifactFileRole
    path: Path
    filename: str
    mime_type: str
    size_bytes: int


def public_files(artifact: Artifact) -> list[PublicFile]:
    if revision_of(artifact.artifact_metadata) is not None:
        return _revised_files(artifact)
    return [_stored(artifact, file) for file in artifact.files]


def public_content(artifact: Artifact) -> str | None:
    if artifact.format in GENERATION_INPUT_FORMATS:
        return None
    return artifact.document.content


def _revised_files(artifact: Artifact) -> list[PublicFile]:
    files: list[PublicFile] = []
    try:
        download = revised_download(artifact, "changes")
    except DownloadUnavailableError:
        download = None  # The external file is gone: no download is offered.
    if download is not None:
        try:
            size = download.path.stat().st_size
        except OSError:
            size = None  # Removed between the check and the read.
        if size is not None:
            version = version_of(artifact.artifact_metadata)
            # From the title: the uploaded file's name stays private. Its
            # suffix is kept, so a macro workbook stays one.
            suffix = Path(download.filename).suffix
            files.append(
                PublicFile(
                    role=ArtifactFileRole.PRIMARY,
                    path=download.path,
                    filename=(
                        download_name(
                            f"{artifact.document.title}{suffix}",
                            version.number,
                            DEFAULT_SUFFIX["changes"],
                        )
                        if version is not None
                        else download.filename
                    ),
                    mime_type=download.mime,
                    size_bytes=size,
                )
            )
    preview = next(
        (file for file in artifact.files if file.role is ArtifactFileRole.PREVIEW),
        None,
    )
    if preview is not None:
        files.append(_stored(artifact, preview))
    return files


def _stored(artifact: Artifact, file) -> PublicFile:
    return PublicFile(
        role=file.role,
        path=get_storage_settings().data_dir / file.storage_key,
        filename=download_filename(artifact.document.title, file.mime_type),
        mime_type=file.mime_type,
        size_bytes=file.size_bytes,
    )
