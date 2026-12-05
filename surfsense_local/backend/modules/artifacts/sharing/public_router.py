from pathlib import Path

from fastapi import APIRouter, HTTPException, Response, status
from fastapi.responses import FileResponse, HTMLResponse

from api.dependencies import SessionDep
from modules.artifacts.models import ArtifactFileRole
from modules.artifacts.sharing.page import (
    PAGE_HEADERS,
    download_filename,
    inline_mime,
    render_not_found_page,
    render_notebook_page,
)
from modules.artifacts.sharing.schemas import PublicNotebookRead
from modules.artifacts.sharing.service import shared_artifact
from shared.config import get_storage_settings

router = APIRouter(tags=["public"])

# Revocation must win over a cache, and a capability URL must not linger in a
# shared proxy or leak through a Referer.
_NO_STORE = {
    "Cache-Control": "no-store",
    "Pragma": "no-cache",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}


@router.get(
    "/notebook/{token}",
    response_class=HTMLResponse,
    include_in_schema=False,
)
def notebook_page(token: str, session: SessionDep) -> HTMLResponse:
    try:
        share, artifact = shared_artifact(session, token)
    except HTTPException:
        return HTMLResponse(
            render_not_found_page(),
            status_code=status.HTTP_404_NOT_FOUND,
            headers=PAGE_HEADERS,
        )
    return HTMLResponse(render_notebook_page(artifact, share), headers=PAGE_HEADERS)


@router.get(
    "/public/notebooks/{token}",
    response_model=PublicNotebookRead,
    include_in_schema=False,
)
def notebook_json(
    token: str, session: SessionDep, response: Response
) -> PublicNotebookRead:
    share, artifact = shared_artifact(session, token)
    response.headers.update(_NO_STORE)
    return PublicNotebookRead.of(artifact, share.created_at)


@router.get(
    "/public/notebooks/{token}/files/{role}",
    response_class=FileResponse,
    include_in_schema=False,
)
def notebook_file(
    token: str,
    role: ArtifactFileRole,
    session: SessionDep,
    download: bool = False,
) -> FileResponse:
    _share, artifact = shared_artifact(session, token)
    file = next((file for file in artifact.files if file.role is role), None)
    if file is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not found")

    path = _inside_data_dir(file.storage_key)
    mime_type = file.mime_type
    disposition = "attachment" if download or not inline_mime(mime_type) else "inline"
    filename = download_filename(artifact.document.title, mime_type)
    # A player reads a podcast for minutes; end the write transaction before
    # the first byte leaves, as the owner's file route does.
    session.commit()

    if path is None or not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not found")
    return FileResponse(
        path,
        filename=filename,
        media_type=mime_type,
        content_disposition_type=disposition,
        headers=_NO_STORE,
    )


def _inside_data_dir(storage_key: str) -> Path | None:
    """A stored key is app-made, but a public route still refuses one that
    would resolve outside the data folder."""
    root = get_storage_settings().data_dir.resolve()
    path = (root / storage_key).resolve()
    return path if path.is_relative_to(root) else None
