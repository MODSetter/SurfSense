from fastapi import APIRouter, status
from pydantic import BaseModel

from api.dependencies import SessionDep, transact
from modules.llm.catalog.remote.rows import CUSTOM
from modules.llm.connections.router import save_connection
from modules.llm.models import ProviderConnection
from modules.llm.providers.gradium.connection import API_URL, GRADIUM
from modules.llm.schemas import ConnectionRead

router = APIRouter(prefix="/connections")


class GradiumWrite(BaseModel):
    label: str
    api_key: str


@router.post("/gradium", status_code=status.HTTP_201_CREATED)
async def connect_gradium(payload: GradiumWrite, session: SessionDep) -> ConnectionRead:
    connection = ProviderConnection(
        label=payload.label,
        # What the table's check takes; `auth_kind` says which API it speaks.
        provider="openai_compatible",
        base_url=API_URL,
        catalog_provider=CUSTOM,
        auth_kind=GRADIUM,
    )
    connection.api_key = payload.api_key
    session.add(connection)
    return await transact(session, save_connection, connection)
