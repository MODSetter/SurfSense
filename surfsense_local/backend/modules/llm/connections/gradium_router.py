from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from api.dependencies import SessionDep, transact
from modules.egress import service as egress
from modules.llm.catalog.remote.rows import CUSTOM
from modules.llm.connections.router import gradium_key, save_connection
from modules.llm.connections.serves import served_by
from modules.llm.model_type import ModelType
from modules.llm.models import ProviderConnection
from modules.llm.providers.gradium.connection import API_URL, GRADIUM
from modules.llm.schemas import ConnectionRead

router = APIRouter(prefix="/connections")


class GradiumOption(BaseModel):
    serves: list[ModelType]


class GradiumWrite(BaseModel):
    label: str
    api_key: str


@router.get("/gradium")
def gradium_option() -> GradiumOption:
    """Which slots offer it, so no picker decides."""
    return GradiumOption(serves=list(served_by(GRADIUM)))


@router.post("/gradium", status_code=status.HTTP_201_CREATED)
async def connect_gradium(payload: GradiumWrite, session: SessionDep) -> ConnectionRead:
    label = payload.label.strip()
    if not label:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "label must not be empty"
        )
    api_key = gradium_key(payload.api_key)
    # Nothing is sent yet, but the app asks here, as for ElevenLabs, rather
    # than leave the user to find the switch when the models will not list.
    await transact(session, _require_grant)
    connection = ProviderConnection(
        label=label,
        # What the table's check takes; `auth_kind` says which API it speaks.
        provider="openai_compatible",
        base_url=API_URL,
        catalog_provider=CUSTOM,
        auth_kind=GRADIUM,
    )
    connection.api_key = api_key
    session.add(connection)
    return await transact(session, save_connection, connection)


def _require_grant(session: Session) -> None:
    egress.require(session, egress.host_destination(API_URL), calling=False)
