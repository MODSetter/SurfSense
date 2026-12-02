from sqlalchemy import CheckConstraint, false
from sqlalchemy.orm import Mapped, mapped_column

from shared.db import Base


class WebSearchSettings(Base):
    """One row: the SearXNG server the user chose, and whether WebRouter searches when they chose none."""

    __tablename__ = "web_search_settings"
    __table_args__ = (CheckConstraint("id = 1", name="singleton"),)

    id: Mapped[int] = mapped_column(primary_key=True, default=1)
    searxng_url: Mapped[str | None] = mapped_column(default=None)
    webrouter: Mapped[bool] = mapped_column(server_default=false(), default=False)
