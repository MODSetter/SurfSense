from datetime import datetime

from sqlalchemy import ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from shared.db import Base


class ArtifactShare(Base):
    """One capability URL for one artifact generation.

    The token is the only credential a public reader needs, so it is minted
    from a CSPRNG and never derived from an id. `generation` pins the link to
    the bytes it was shared from: a regenerate bumps the artifact's generation
    and the old token stops resolving instead of silently serving new content.
    """

    __tablename__ = "artifact_shares"
    __table_args__ = (
        UniqueConstraint("artifact_id"),
        UniqueConstraint("token"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    artifact_id: Mapped[int] = mapped_column(
        ForeignKey("artifacts.id", ondelete="CASCADE")
    )
    token: Mapped[str] = mapped_column(String(64))
    generation: Mapped[int]
    expires_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.now()
    )
