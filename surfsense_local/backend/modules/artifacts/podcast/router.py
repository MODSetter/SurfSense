from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from api.dependencies import SessionDep
from modules.artifacts.podcast.brief import PodcastBrief, languages, speaker_limit
from modules.artifacts.podcast.service import open_brief
from modules.llm.voices.elevenlabs_roster import VoicesProblem
from modules.llm.voices.voice import Voice
from modules.workspaces.dependencies import WorkspaceDep

router = APIRouter(tags=["studio"])


class VoicedByRead(BaseModel):
    server: str
    model: str
    # Where the user picks voices to add, when the server lists none.
    voices_page: str | None = None


class BriefRead(BaseModel):
    brief: PodcastBrief
    # Empty only for a server model with no voices added yet.
    voices: list[Voice]
    voices_source: Literal["local", "server", "published", "saved"]
    # The server that voices it; None for a model on this computer.
    voiced_by: VoicedByRead | None
    languages: list[str]
    # Why a server model has no voices, when it is not simply that it lists none.
    problem: VoicesProblem | None = None
    # Gradium voices three; other models as many as a brief allows.
    max_speakers: int


@router.get(
    "/workspaces/{workspace_id}/studio/podcast/brief",
    response_model=BriefRead,
    summary="The podcast brief to review before generating",
)
def podcast_brief(workspace: WorkspaceDep, session: SessionDep) -> BriefRead:
    brief, roster = open_brief(session, workspace)
    by = roster.voiced_by
    return BriefRead(
        brief=brief,
        voices=roster.voices,
        voices_source=roster.source,
        voiced_by=VoicedByRead(
            server=by.server, model=by.model, voices_page=by.voices_page
        )
        if by
        else None,
        languages=languages(roster.voices),
        problem=roster.problem,
        max_speakers=speaker_limit(roster),
    )
