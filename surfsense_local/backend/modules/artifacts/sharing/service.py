import secrets
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from modules.artifacts.comic.pages import is_comic_page
from modules.artifacts.models import Artifact
from modules.artifacts.refused import refused
from modules.artifacts.sharing.models import ArtifactShare
from modules.artifacts.sharing.schemas import ArtifactShareRead
from modules.documents.models import DocumentStatus

# 256 bits, URL-safe: guessing one is not a realistic attack, and it is never
# an artifact id, a document id or a hash of either.
TOKEN_BYTES = 32
SHARE_PATH = "/notebook/{token}"
NOT_FOUND = "not found"


def share_path(token: str) -> str:
    return SHARE_PATH.format(token=token)


def share_state(session: Session, artifact: Artifact) -> ArtifactShareRead:
    share = _row(session, artifact.id)
    if share is None or not _usable(share, artifact):
        return ArtifactShareRead(shared=False)
    return ArtifactShareRead(
        shared=True,
        token=share.token,
        path=share_path(share.token),
        created_at=share.created_at,
        expires_at=share.expires_at,
    )


def share_artifact(
    session: Session, artifact: Artifact, expires_in_days: int | None
) -> ArtifactShare:
    """Mint a fresh token, rotating any previous one for this artifact."""
    _require_shareable(artifact)
    now = datetime.now(UTC)
    share = _row(session, artifact.id)
    if share is None:
        share = ArtifactShare(artifact_id=artifact.id)
        session.add(share)
    share.token = secrets.token_urlsafe(TOKEN_BYTES)
    share.generation = artifact.generation
    share.revoked_at = None
    share.expires_at = (
        now + timedelta(days=expires_in_days) if expires_in_days is not None else None
    )
    session.flush()
    return share


def revoke_share(session: Session, artifact: Artifact) -> None:
    """Stop a token from resolving; repeating the call is harmless."""
    share = _row(session, artifact.id)
    if share is not None and share.revoked_at is None:
        share.revoked_at = datetime.now(UTC)
        session.flush()


def shared_artifact(session: Session, token: str) -> tuple[ArtifactShare, Artifact]:
    """Resolve a public token, or 404 for every reason alike.

    Unknown, revoked, expired, stale-generation and unready artifacts share one
    answer, so a reader cannot tell whether a token ever existed.
    """
    share = session.scalar(select(ArtifactShare).where(ArtifactShare.token == token))
    if share is None:
        raise _not_found()
    artifact = session.get(Artifact, share.artifact_id)
    if artifact is None or not _usable(share, artifact):
        raise _not_found()
    return share, artifact


def _row(session: Session, artifact_id: int) -> ArtifactShare | None:
    return session.scalar(
        select(ArtifactShare).where(ArtifactShare.artifact_id == artifact_id)
    )


def _usable(share: ArtifactShare, artifact: Artifact) -> bool:
    now = datetime.now(UTC)
    if share.revoked_at is not None:
        return False
    if share.expires_at is not None and share.expires_at <= now:
        return False
    if share.generation != artifact.generation:
        return False
    if artifact.document.status is not DocumentStatus.READY:
        return False
    return not is_comic_page(artifact.artifact_metadata)


def _require_shareable(artifact: Artifact) -> None:
    if is_comic_page(artifact.artifact_metadata):
        raise refused(
            status.HTTP_409_CONFLICT,
            "a comic page is shared through its comic",
            "comic_page_not_shareable",
        )
    if artifact.document.status is not DocumentStatus.READY:
        raise refused(
            status.HTTP_409_CONFLICT,
            "this artifact is not ready yet",
            "artifact_not_ready",
        )


def _not_found() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, NOT_FOUND)
