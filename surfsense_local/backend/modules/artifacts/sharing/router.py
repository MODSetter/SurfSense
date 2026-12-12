from fastapi import APIRouter, Response, status

from api.dependencies import SessionDep
from modules.artifacts.dependencies import ArtifactDep
from modules.artifacts.sharing.schemas import ArtifactShareRead, ShareCreate
from modules.artifacts.sharing.service import (
    revoke_share,
    share_artifact,
    share_path,
    share_state,
)

router = APIRouter(tags=["studio"])


@router.get(
    "/artifacts/{artifact_id}/share",
    response_model=ArtifactShareRead,
    summary="Read an artifact's public link",
)
def read_share(artifact: ArtifactDep, session: SessionDep) -> ArtifactShareRead:
    return share_state(session, artifact)


@router.post(
    "/artifacts/{artifact_id}/share",
    response_model=ArtifactShareRead,
    summary="Share an artifact, or rotate its public link",
)
def create_share(
    artifact: ArtifactDep,
    session: SessionDep,
    payload: ShareCreate | None = None,
) -> ArtifactShareRead:
    expires_in_days = payload.expires_in_days if payload is not None else None
    share = share_artifact(session, artifact, expires_in_days)
    return ArtifactShareRead(
        shared=True,
        token=share.token,
        path=share_path(share.token),
        created_at=share.created_at,
        expires_at=share.expires_at,
    )


@router.delete(
    "/artifacts/{artifact_id}/share",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Stop an artifact's public link",
)
def stop_sharing(artifact: ArtifactDep, session: SessionDep) -> Response:
    revoke_share(session, artifact)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
