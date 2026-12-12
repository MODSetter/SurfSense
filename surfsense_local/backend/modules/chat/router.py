import asyncio
import base64
import binascii
import json
import logging
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import AbstractAsyncContextManager, AsyncExitStack
from dataclasses import asdict
from datetime import UTC, datetime

import anyio
from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from api.dependencies import SessionDep, transact
from modules.agent.agent_threads.turn import RunPlace
from modules.agent.dependencies import LaunchKeyDep
from modules.agent.engine_choice import (
    AgenticRefusedError,
    new_thread_mode,
)
from modules.agent.engines.both_sessions import thread_turns_of
from modules.agent.engines.handover.take_over import take_over
from modules.agent.engines.thread_engine import every_engine, selected_engine
from modules.agent.thread_folder.layout import remove_thread_folder
from modules.chat.budget import (
    IMAGE_TOKENS,
    answer_max_tokens,
    history_budget,
    image_room,
)
from modules.chat.dependencies import ThreadDep
from modules.chat.errors import classify_chat_error, empty_reply_error
from modules.chat.history import TokenCounter, build_messages
from modules.chat.images import store
from modules.chat.images.intake import ImageRefusedError, NormalisedImage, normalise
from modules.chat.images.sources import (
    MAX_SOURCE_IMAGES,
    image_source_paths,
    load_source_images,
)
from modules.chat.models import ChatMessage, ChatThread, MessageRole
from modules.chat.prompt import build_context, resolve_citations
from modules.chat.reasoning import ReasoningTrace
from modules.chat.runs.dependencies import ChatRunsDep
from modules.chat.runs.live_text import save_while_running
from modules.chat.runs.notify import notify_run
from modules.chat.runs.registry import STOP_SETTLE_SECONDS
from modules.chat.runs.run import Run, RunState
from modules.chat.runs.stream import event_stream
from modules.chat.schemas import (
    ImageUpload,
    MessageCreate,
    MessageRead,
    RunStateRead,
    ThreadCreate,
    ThreadRead,
    ThreadUpdate,
)
from modules.chat.title import TITLE_MAX_TOKENS, generate_title
from modules.documents.sources import load_selected_sources
from modules.embedding.active import require_active_index
from modules.llm.activity import ModelBusyError, model_activity, model_key
from modules.llm.admission.pool import Priority
from modules.llm.admission.waiting import wait_in_line
from modules.llm.capability.modes import ChatMode
from modules.llm.providers import llamacpp
from modules.llm.providers.protocols import Generator
from modules.llm.providers.types import Message, PlanUsage
from modules.llm.reads_images import connection_catalog_provider
from modules.llm.reasoning.choice import (
    UnsupportedReasoningChoiceError,
    reasoning_effort_for,
)
from modules.llm.resolution import (
    ModelResolutionError,
    ResolvedGeneration,
    resolve_generation,
)
from modules.llm.subscriptions.plan_usage_frame import plan_usage_frame
from modules.source_scope.resolve import resolve_scope
from modules.source_scope.schemas import SourceScope
from modules.source_scope.thread_scope import store_thread_scope, thread_scope
from modules.usage_statistics.activity_counts import (
    count_agent_turn,
    count_chat_answer,
)
from modules.workspaces.dependencies import WorkspaceDep
from shared.search import Hit, retrieve

router = APIRouter(tags=["chat"])
logger = logging.getLogger(__name__)


@router.post(
    "/workspaces/{workspace_id}/chat/threads",
    response_model=ThreadRead,
    status_code=status.HTTP_201_CREATED,
    summary="Open a chat thread",
)
async def create_thread(
    workspace: WorkspaceDep,
    payload: ThreadCreate,
    session: SessionDep,
    launch_key: LaunchKeyDep,
) -> ChatThread:
    """Open a thread in the mode asked for, else the selected model's default.

    Chosen here and kept: the thread's turns live with whichever engine got it.
    Agentic asked for and refused is a 409, or a 503 when the agent does not
    start, and no thread is left behind.
    """
    try:
        opening = await new_thread_mode(session, payload.mode)
    except AgenticRefusedError as refused:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail={"code": refused.code, "message": str(refused)},
        ) from refused
    thread = await transact(
        session, _new_thread, workspace.id, payload.title, payload.source_scope
    )
    if opening.mode is ChatMode.AGENTIC:
        engine = await transact(session, selected_engine)
        opened = await engine.open_session(session, thread, launch_key)
        if not opened and payload.mode is ChatMode.AGENTIC:
            await transact(session, _delete_thread, thread)
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={
                    "code": "agent_unavailable",
                    "message": "The agent did not start. Try again, or start a "
                    "Basic (Q&A) chat.",
                },
            )
    return thread


@router.get(
    "/workspaces/{workspace_id}/chat/threads",
    response_model=list[ThreadRead],
    summary="List chat threads",
)
def list_threads(
    workspace: WorkspaceDep, session: SessionDep, runs: ChatRunsDep
) -> list[ThreadRead]:
    threads = session.scalars(
        select(ChatThread)
        .where(ChatThread.workspace_id == workspace.id)
        .order_by(ChatThread.created_at.desc())
    ).all()
    return [
        ThreadRead.model_validate(thread).model_copy(
            update=_run_fields(runs.get(thread.id))
        )
        for thread in threads
    ]


def _run_fields(run: Run | None) -> dict:
    """Whether the thread is answering, and where its reply stands."""
    if run is None:
        return {"running": False, "run_state": None}
    state = RunStateRead(state=run.state.state, position=run.state.position)
    return {"running": True, "run_state": state}


@router.patch(
    "/chat/threads/{thread_id}",
    response_model=ThreadRead,
    summary="Rename a chat thread",
)
def update_thread(thread: ThreadDep, payload: ThreadUpdate) -> ChatThread:
    thread.title = payload.title
    return thread


@router.get(
    "/chat/threads/{thread_id}/messages",
    response_model=list[MessageRead],
    summary="Read a thread's messages",
)
async def list_messages(
    thread: ThreadDep, session: SessionDep, launch_key: LaunchKeyDep, runs: ChatRunsDep
) -> Sequence[ChatMessage] | list[dict]:
    if thread.uses_agent:
        answering = runs.get(thread.id) is not None
        return await thread_turns_of(
            session, thread, launch_key, answering, every_engine()
        )
    return await transact(session, _stored_turns, thread)


@router.delete(
    "/chat/threads/{thread_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a thread and its messages",
)
async def delete_thread(
    thread: ThreadDep, session: SessionDep, runs: ChatRunsDep
) -> Response:
    workspace_id, thread_id = thread.workspace_id, thread.id
    # First, so a reply never writes into a thread that is gone; the lock the
    # thread's lookup took is let go, or the reply could not store its end.
    await run_in_threadpool(session.commit)
    await runs.stop(thread_id, STOP_SETTLE_SECONDS)
    folder = None
    # A thread that switched engines has a session in each.
    for engine in every_engine():
        if engine.has_session(thread):
            folder = await engine.forget_thread(thread)
    await transact(session, _delete_thread, thread)
    store.remove_thread(workspace_id, thread_id)
    if folder is not None:
        # Unlinks the views; their cached texts stay for the threads still using them.
        await run_in_threadpool(remove_thread_folder, folder)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _delete_thread(session: Session, thread: ChatThread) -> None:
    """Delete the row; its messages cascade and its artifacts are kept.

    `transact` commits before the caller removes the files, which a rollback
    would otherwise leave pointing at nothing.
    """
    session.delete(thread)


@router.get(
    "/chat/threads/{thread_id}/messages/{message_id}/images/{index}",
    response_class=FileResponse,
    summary="Read an image a turn carried",
)
def read_message_image(
    thread: ThreadDep, message_id: int, index: int, session: SessionDep
) -> FileResponse:
    message = session.get(ChatMessage, message_id)
    references = (
        message.content.get("images", [])
        if message is not None and message.chat_thread_id == thread.id
        else []
    )
    if not 0 <= index < len(references):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such image")
    path = store.image_path(references[index])
    if not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "the image is no longer on disk")
    # Only PNG and JPEG are ever stored, so inline cannot run a script.
    return FileResponse(path, media_type=references[index]["mime"])


@router.post(
    "/chat/threads/{thread_id}/messages",
    summary="Send a message and stream the grounded reply",
)
async def send_message(
    thread: ThreadDep,
    payload: MessageCreate,
    session: SessionDep,
    launch_key: LaunchKeyDep,
    runs: ChatRunsDep,
    request: Request,
) -> StreamingResponse:
    if runs.get(thread.id) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "this thread is still answering")
    if thread.uses_agent:
        place = RunPlace(
            runs, request.app.state.session_factory, request.app.state.broker
        )
        # The selected model decides the engine; crossing to the other, or to a
        # new session of the same, hands over.
        taking = await transact(session, selected_engine)
        handover = await take_over(session, thread, taking, launch_key)
        started = await taking.run_turn(
            session, thread, payload, launch_key, place, handover
        )
        # Counted once the engine took the turn; a refused one raised above.
        await count_agent_turn()
        return started
    resolved, history, hits, retried, scope_record, indexing = await transact(
        session, _ground, thread, payload
    )
    selected = resolved.selection
    generator = resolved.generator
    try:
        reasoning_effort = reasoning_effort_for(
            selected,
            connection_catalog_provider(session, selected),
            payload.reasoning,
        )
    except UnsupportedReasoningChoiceError as error:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)) from error
    # Asked once: it gates attachments and decides whether sources send pictures.
    sees = await generator.sees_images(selected.name)
    images = await _accepted_images(payload.images, sees)
    should_generate_title = (
        not history and (thread.title or "").casefold() == "new chat"
    )
    grounding = build_context(hits, resolved.tier, indexing)
    citations = grounding.citations
    logger.info(
        "chat: model %s/%s answering on the %s prompt (%s excerpts)",
        selected.provider,
        selected.name,
        resolved.tier,
        len(citations),
    )
    n_ctx = await _context_tokens_or_none(generator, selected.name)
    prompt_chars = (
        len(grounding.instruction) + len(grounding.excerpts or "") + len(payload.text)
    )
    _refuse_images_past_window(len(images), n_ctx, prompt_chars)
    found = await _source_images(session, hits, sees, n_ctx, len(images))
    prompt = await build_messages(
        grounding.instruction,
        history,
        payload.text,
        excerpts=grounding.excerpts,
        images=[image.as_part() for image in (*images, *found)],
        history_budget=history_budget(n_ctx),
        token_count=_token_counter(generator, selected.name),
        history_start_id=thread.history_start_message_id,
    )

    activity_key = model_key(selected.provider, selected.name, selected.connection_id)
    try:
        await model_activity.acquire_use(activity_key)
    except ModelBusyError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    try:
        # The IDs are the stable identities the client uses throughout the stream.
        user_message, assistant_message = await transact(
            session,
            _open_turn,
            thread,
            payload.text,
            images,
            retried,
            scope_record,
            prompt.history_start_id,
        )
        user_created_at = _iso(user_message.created_at)
        if retried:
            await transact(session, _sweep_images, thread)
    except Exception:
        await model_activity.release_use(activity_key)
        raise

    # The run outlives this request, so it keeps its own session.
    session_factory = request.app.state.session_factory
    admission = request.app.state.local_admission
    local = selected.provider == llamacpp.PROVIDER
    thread_id, user_id, assistant_id = thread.id, user_message.id, assistant_message.id

    async def stream(run: Run) -> AsyncIterator[bytes]:
        with session_factory() as session:
            thread, user_message, assistant_message = await transact(
                session, _reload_turn, thread_id, user_id, assistant_id
            )
            async for frame in _reply(
                run, session, thread, user_message, assistant_message
            ):
                yield frame

    async def _reply(
        run: Run,
        session: Session,
        thread: ChatThread,
        user_message: ChatMessage,
        assistant_message: ChatMessage,
    ) -> AsyncIterator[bytes]:
        parts: list[str] = []
        failed = False
        answered = False
        # The error frame's kind and message, stored with the turn as its ending.
        failure: tuple[str, str] | None = None
        title: str | None = None
        yield _frame(
            {
                "type": "accepted",
                "user_message_id": user_message.id,
                "assistant_message_id": assistant_message.id,
                "user_created_at": user_created_at,
            }
        )
        yield _frame(
            {
                "type": "citation-catalog",
                "items": [asdict(citation) for citation in citations],
            }
        )
        cited: list[dict] = []
        answer = ""
        assistant_completed_at: str | None = None
        trace = ReasoningTrace()
        saved_parts = 0

        def unsaved() -> tuple[str, list[dict]] | None:
            nonlocal saved_parts
            if len(parts) == saved_parts:
                return None
            saved_parts = len(parts)
            text, used = resolve_citations("".join(parts), citations)
            return text, [asdict(citation) for citation in used]

        def turn(
            sent: list[Message], max_tokens: int | None
        ) -> Callable[[Callable[[int], None]], AbstractAsyncContextManager[None]]:
            """The local runtime's room for one generation; a remote model has
            its own servers and never waits here."""
            return lambda tell: admission.admitted(
                selected.name, sent, max_tokens, Priority.INTERACTIVE, tell
            )

        saver = asyncio.create_task(
            save_while_running(session_factory, assistant_message.id, unsaved)
        )
        try:
            if should_generate_title:
                try:
                    async with AsyncExitStack() as held:
                        if local:
                            async for place in wait_in_line(
                                held,
                                turn([Message("user", payload.text)], TITLE_MAX_TOKENS),
                            ):
                                run.set_state(RunState("queued", place))
                        title = await generate_title(
                            generator, selected.name, payload.text
                        )
                    if title:
                        # Shown optimistically; the rename only commits below if
                        # this turn ends up with a real reply, keeping a thread
                        # from staying renamed with nothing in it after a reload.
                        yield _frame({"type": "thread-title-update", "title": title})
                except Exception:
                    await transact(session, _rolled_back)
                    logger.warning(
                        "Chat title generation failed for thread %s",
                        thread.id,
                        exc_info=True,
                    )
            try:
                async with AsyncExitStack() as held:
                    max_tokens = answer_max_tokens(n_ctx)
                    if local:
                        async for place in wait_in_line(
                            held, turn(prompt.messages, max_tokens)
                        ):
                            run.set_state(RunState("queued", place))
                    run.set_state(RunState("running"))
                    # Said once per reply, and again only if it changes.
                    plan_said: PlanUsage | None = None
                    async for delta in generator.chat_deltas(
                        selected.name,
                        prompt.messages,
                        max_tokens=max_tokens,
                        # None leaves the model to its own default.
                        reasoning=None if payload.thinking else False,
                        reasoning_effort=reasoning_effort,
                        # An endpoint that routes by it keeps the thread on one cache.
                        conversation=f"surfsense-thread-{thread.id}",
                    ):
                        if delta.plan_usage is not None:
                            if delta.plan_usage != plan_said:
                                plan_said = delta.plan_usage
                                yield _frame(plan_usage_frame(plan_said))
                            continue
                        if delta.progress is not None:
                            yield _frame(
                                {
                                    "type": "prompt-progress",
                                    "processed": delta.progress.processed,
                                    "total": delta.progress.total,
                                }
                            )
                            continue
                        if delta.reasoning:
                            trace.add(delta.text)
                            yield _frame({"type": "reasoning", "text": delta.text})
                            continue
                        if (duration_ms := trace.end()) is not None:
                            yield _frame(
                                {"type": "reasoning-end", "duration_ms": duration_ms}
                            )
                        parts.append(delta.text)
                        yield _frame({"type": "delta", "text": delta.text})
                # A think that used the whole budget never reaches an answer.
                if (duration_ms := trace.end()) is not None:
                    yield _frame({"type": "reasoning-end", "duration_ms": duration_ms})
                answered = True
            except Exception as exc:
                # Surfaced as an event; a turn with no content at all is
                # discarded below rather than left as an empty, unexplained
                # reply. `finally` still runs on a client disconnect (that
                # raises outside Exception), so a partial reply is never lost.
                kind, message = classify_chat_error(exc, selected.provider)
                failure = (kind, message)
                yield _frame(
                    {
                        "type": "error",
                        "kind": kind,
                        "message": message,
                        "provider": selected.provider,
                    }
                )
                failed = True
        finally:
            # A stop cancels the run mid-reply; the turn still has to settle.
            with anyio.CancelScope(shield=True):
                saver.cancel()
                await asyncio.gather(saver, return_exceptions=True)
                if not parts and run.stop_requested:
                    # Stopped before a word: the person chose to, and there is
                    # nothing to keep.
                    await transact(
                        session, _discard_turn, user_message, assistant_message
                    )
                    if images:
                        await transact(session, _sweep_images, thread)
                else:
                    # Kept, failed or not: a question that vanished would hide
                    # what went wrong from a window that was elsewhere. The
                    # rename waits for a real reply, so a failed first turn
                    # leaves the thread's name alone.
                    if parts and should_generate_title and title:
                        await transact(session, _rename, thread, title)
                    # Rewrite [n] to [citation:<chunk_id>]. Invented tokens are dropped.
                    answer, used = resolve_citations("".join(parts), citations)
                    cited = [asdict(citation) for citation in used]
                    if not parts and failure is None and answered:
                        failure = empty_reply_error()
                    ending = _ending(
                        failure,
                        cut_off=not answered and failure is None,
                        stopped=run.stop_requested,
                    )
                    await transact(
                        session,
                        _complete,
                        assistant_message,
                        answer,
                        cited,
                        trace.stored(),
                        ending,
                    )
                    assistant_completed_at = _iso(assistant_message.completed_at)
                    # Only a reply with text counts as the model having answered.
                    if parts:
                        await count_chat_answer(selected.provider)

        if not parts:
            if not failed:
                # Closing with nothing to say is still a failure the person
                # should see, not a silent empty reply.
                kind, message = empty_reply_error()
                yield _frame(
                    {
                        "type": "error",
                        "kind": kind,
                        "message": message,
                        "provider": selected.provider,
                    }
                )
            yield _DONE
            return

        if cited:
            yield _frame({"type": "citations", "items": cited})
        yield _frame(
            {
                "type": "completed",
                "assistant_completed_at": assistant_completed_at,
                "text": answer,
            }
        )
        yield _DONE

    broker = request.app.state.broker
    workspace_id = thread.workspace_id

    async def ended() -> None:
        await model_activity.release_use(activity_key)
        notify_run(broker, workspace_id, thread_id, "done")

    def moved(state: RunState) -> None:
        notify_run(broker, workspace_id, thread_id, state.state)

    run = runs.start(thread_id, stream, on_end=ended, on_state=moved)
    notify_run(broker, workspace_id, thread_id, "running")
    # This request only follows the run: hanging up leaves it generating.
    return event_stream(run.follow())


async def _accepted_images(
    uploads: list[ImageUpload], sees: bool | None
) -> list[NormalisedImage]:
    """The turn's images, normalised, or the refusal that stores nothing.

    Only a definite no refuses: an unreadable runtime lets the turn through,
    and llama-server's own error stops an image it cannot take.
    """
    if not uploads:
        return []
    if sees is False:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This model can't read images. Choose one that can, or send the text alone.",
        )
    try:
        return await run_in_threadpool(_normalised, uploads)
    except ImageRefusedError as error:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, str(error)
        ) from error


def _refuse_images_past_window(
    attached: int, n_ctx: int | None, text_chars: int
) -> None:
    """Refuse before anything is stored a turn whose images overflow even at
    Gemma 3's 256 each: trimming history cannot make room for them, so the model would only
    fail it later as `context_too_long`."""
    room = image_room(n_ctx, text_chars)
    if room is None or attached <= room:
        return
    raise HTTPException(
        status.HTTP_409_CONFLICT,
        (
            "This model's context window has no room for images."
            if room == 0
            else f"This model's context window has room for at most {room} "
            + ("image." if room == 1 else "images.")
        )
        + " Send fewer, or choose a model with a larger window.",
    )


async def _source_images(
    session: Session,
    hits: list[Hit],
    sees: bool | None,
    n_ctx: int | None,
    attached: int,
) -> list[NormalisedImage]:
    """Retrieved image sources, only for a model known to see, and only as many
    as the window has room for once the person's own images are paid for."""
    room = (history_budget(n_ctx) - IMAGE_TOKENS * attached) // IMAGE_TOKENS
    limit = min(MAX_SOURCE_IMAGES, room)
    if sees is not True or limit <= 0 or not hits:
        return []
    paths = await transact(session, image_source_paths, hits, limit)
    return await run_in_threadpool(load_source_images, paths)


def _normalised(uploads: list[ImageUpload]) -> list[NormalisedImage]:
    images = []
    for upload in uploads:
        try:
            data = base64.b64decode(upload.data, validate=True)
        except binascii.Error as error:
            raise ImageRefusedError("an image was not valid base64") from error
        images.append(normalise(data))
    return images


# The stream's session work, each piece one short transaction off the event loop.


def _new_thread(
    session: Session, workspace_id: int, title: str, scope: SourceScope | None
) -> ChatThread:
    """Insert the thread; the id and timestamps come from the database."""
    thread = ChatThread(workspace_id=workspace_id, title=title)
    session.add(thread)
    session.flush()
    if scope is not None:
        store_thread_scope(session, thread, scope)
    session.refresh(thread)
    return thread


def _stored_turns(session: Session, thread: ChatThread) -> Sequence[ChatMessage]:
    """A chat thread's turns, oldest first."""
    return session.scalars(
        select(ChatMessage)
        .where(ChatMessage.chat_thread_id == thread.id)
        .order_by(ChatMessage.created_at)
    ).all()


def _ground(
    session: Session, thread: ChatThread, payload: MessageCreate
) -> tuple[
    ResolvedGeneration, Sequence[ChatMessage], list[Hit], list[ChatMessage], dict, int
]:
    """The model to answer with, the turns so far, the passages to cite, the
    failed turn a retry replaces, what the user turn records of the sources it
    used, and how many of them are still being read."""
    try:
        resolved = resolve_generation(session)
    except ModelResolutionError as error:
        raise HTTPException(status.HTTP_409_CONFLICT, str(error)) from error
    # A sent scope is stored and used in this one transaction, so ticking a box
    # and pressing Enter cannot race. An explicit id list keeps today's meaning.
    scope = None
    record: dict = {}
    if payload.source_scope is not None:
        stored, scope = store_thread_scope(session, thread, payload.source_scope)
        record = scope.record(stored)
    elif payload.document_ids is not None:
        load_selected_sources(session, thread.workspace_id, payload.document_ids)
    else:
        stored = thread_scope(thread)
        scope = resolve_scope(session, thread.workspace_id, stored)
        record = scope.record(stored)
    # Keep numpy/onnxruntime lazy: only chat and ingestion need this module.
    from modules.embedding.encoder import missing_files

    if missing_files(require_active_index(session).spec):
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "local embedding model is not installed; "
            "run `uv run scripts/fetch_embedding_model.py`",
        )
    # History is the turns already stored; the new user turn is appended after.
    history = session.scalars(
        select(ChatMessage)
        .where(ChatMessage.chat_thread_id == thread.id)
        .order_by(ChatMessage.created_at)
    ).all()
    retried = _retried_turn(history, payload.retry_of)
    if retried:
        history = history[:-2]
    hits = retrieve(
        session,
        thread.workspace_id,
        payload.text,
        document_ids=payload.document_ids,
        scope=scope,
    )
    # An explicit id list never counts any: it is refused above while one is not ready.
    indexing = scope.counts.indexing if scope is not None else 0
    return resolved, history, hits, retried, record, indexing


# The endings a retry may replace. A stopped or completed reply is the
# person's own result, not a failure to try again.
_RETRYABLE = frozenset({"error", "interrupted"})


def _retried_turn(
    history: Sequence[ChatMessage], retry_of: int | None
) -> list[ChatMessage]:
    """The failed pair `retry_of` names, which must be the thread's latest."""
    if retry_of is None:
        return []
    latest = list(history[-2:])
    if (
        len(latest) != 2
        or latest[1].id != retry_of
        or latest[1].role is not MessageRole.ASSISTANT
        or latest[1].content.get("ending", {}).get("type") not in _RETRYABLE
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "only the latest failed reply can be retried"
        )
    return latest


def _open_turn(
    session: Session,
    thread: ChatThread,
    text: str,
    images: list[NormalisedImage],
    replaces: list[ChatMessage],
    scope_record: dict,
    history_start_id: int | None,
) -> tuple[ChatMessage, ChatMessage]:
    # In the same transaction as the new turn, so a retry never shows the
    # question twice or loses it.
    for message in replaces:
        session.delete(message)
    # Stored with the turn, so the next one starts its history at the same message.
    thread.history_start_message_id = history_start_id
    references = [
        store.store(image, thread.workspace_id, thread.id) for image in images
    ]
    # `images` only when there are some, so every row before them stays as it was.
    content: dict = {
        "text": text,
        **({"images": references} if references else {}),
        **scope_record,
    }
    user_message = ChatMessage(
        chat_thread_id=thread.id, role=MessageRole.USER, content=content
    )
    assistant_message = ChatMessage(
        chat_thread_id=thread.id,
        role=MessageRole.ASSISTANT,
        content={"text": "", "citations": []},
    )
    session.add_all((user_message, assistant_message))
    session.flush()
    session.refresh(user_message)  # created_at is server-side; load it here
    return user_message, assistant_message


def _reload_turn(
    session: Session, thread_id: int, user_id: int, assistant_id: int
) -> tuple[ChatThread, ChatMessage, ChatMessage]:
    """The turn's rows in the run's own session."""
    return (
        session.get_one(ChatThread, thread_id),
        session.get_one(ChatMessage, user_id),
        session.get_one(ChatMessage, assistant_id),
    )


def _sweep_images(session: Session, thread: ChatThread) -> None:
    """Remove the files a discarded turn alone pointed at."""
    contents = session.scalars(
        select(ChatMessage.content).where(ChatMessage.chat_thread_id == thread.id)
    ).all()
    store.remove_unreferenced(
        thread.workspace_id, thread.id, store.referenced_keys(list(contents))
    )


def _rename(_session: Session, thread: ChatThread, title: str) -> None:
    thread.title = title


def _discard_turn(
    session: Session, user_message: ChatMessage, assistant_message: ChatMessage
) -> None:
    """A turn that produced no content at all leaves no trace, not a blank reply."""
    session.delete(assistant_message)
    session.delete(user_message)


def _complete(
    _session: Session,
    message: ChatMessage,
    answer: str,
    cited: list[dict],
    reasoning: dict | None,
    ending: dict | None = None,
) -> None:
    message.content = {"text": answer, "citations": cited}
    if reasoning is not None:
        message.content["reasoning"] = reasoning
    if ending is not None:
        message.content["ending"] = ending
    message.completed_at = datetime.now(UTC)


def _ending(
    failure: tuple[str, str] | None, *, cut_off: bool, stopped: bool
) -> dict | None:
    """How the turn ended, stored with it; None for a reply that completed.

    A run cut off without a stop is the app going away under it.
    """
    if failure is not None:
        kind, message = failure
        return {"type": "error", "kind": kind, "message": message}
    if cut_off:
        return {"type": "stopped"} if stopped else {"type": "interrupted"}
    return None


def _rolled_back(session: Session) -> None:
    """Drop whatever a failed title left half done, off the event loop."""
    session.rollback()


def _iso(instant: datetime) -> str:
    """Spelled as Pydantic spells the REST timestamps: UTC as Z."""
    return instant.isoformat().replace("+00:00", "Z")


async def _context_tokens_or_none(generator: Generator, model: str) -> int | None:
    """The model's window, or None on anything short of a clean answer.

    A transient failure to read it must not fail the turn: it only narrows how
    the prompt is budgeted, and the unknown-window fallback in
    `modules.chat.budget` is exactly today's behavior.
    """
    try:
        return await generator.context_tokens(model)
    except Exception:
        logger.warning("Could not read the context window for %s", model, exc_info=True)
        return None


def _token_counter(generator: Generator, model: str) -> TokenCounter:
    """A per-turn counter bound to this turn's model, defensive the same way
    `_context_tokens_or_none` is: a failure here only widens the heuristic
    `build_messages` already falls back to for that one turn, never the turn."""

    async def count(text: str) -> int | None:
        try:
            return await generator.token_count(model, text)
        except Exception:
            logger.warning("Could not count tokens for %s", model, exc_info=True)
            return None

    return count


def _frame(payload: dict) -> bytes:
    """One SSE data frame in the stream's accepted/delta/terminal protocol."""
    return f"data: {json.dumps(payload)}\n\n".encode()


_DONE = b"data: [DONE]\n\n"
