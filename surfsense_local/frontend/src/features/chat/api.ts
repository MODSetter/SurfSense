import type {
  AgentStep,
  TurnSources,
  UnavailablePlugin,
} from "@/features/agent/api"
import type { ReasoningChoice } from "@/features/models/selection/api"
import type { SourceScope } from "@/features/sources/tree/scope-state"

import { mentionedSourcesOf, type ShownMention } from "./mentions/mention-text"
import { request, requestJson, requestVoid } from "@/lib/api"

import type { NewChatChoice } from "./modes/new-chat-mode"
import {
  parseNumberedSseStream,
  type ChatErrorKind,
  type Citation,
  type NumberedEvent,
} from "./sse"

export type ChatThread = {
  id: number
  workspace_id: number
  title: string | null
  // The agent answers this thread: it opened in Agentic mode, and keeps it.
  uses_agent: boolean
  // The ticks it stored; null is every source. The API always sends it;
  // optional only for the fallback in use-thread-scope.ts.
  source_scope?: SourceScope | null
  created_at: string
  updated_at: string
  // A reply is being generated for it right now. Absent on a thread the
  // client made itself before the list was read again.
  running?: boolean
  // Where that reply stands; null when nothing is being generated.
  run_state?: {
    state: "queued" | "running" | "needs-approval"
    position: number | null
  } | null
}

/** How a stored reply ended; absent for one that completed. */
export type TurnEnding =
  | {
      type: "error"
      // `agent_thread_outdated` and `agent_model_unsupported` are client
      // only: the API refuses those turns before any frame.
      kind: ChatErrorKind | "agent_thread_outdated" | "agent_model_unsupported"
      message: string
      provider?: string
      // Client only: our own request failed before the API could classify it.
      local?: boolean
    }
  | { type: "stopped" }
  | { type: "interrupted" }

/** An image a stored turn carried; the bytes are served by the image route. */
export type StoredImage = {
  key: string
  mime: string
  size_bytes: number
  sha256: string
}

/** One attached image as the send request carries it. `mime` is advisory. */
export type ImageUpload = { mime: string | null; data: string }

export type MessageContent = {
  text?: string
  citations?: Citation[]
  // A thinking model's trace, shown folded above the answer.
  reasoning?: { text: string; duration_ms: number | null }
  images?: StoredImage[]
  // An agent reply's tool calls, in the order it made them.
  steps?: AgentStep[]
  // An agent turn's sources, on the user's message.
  scope?: TurnSources
  // What the message named with `@`, for its chips; a deleted source drops out.
  mentions?: ShownMention[]
  // Client only: what a turn not yet stored shows in place of `images`.
  previews?: string[]
  // Client only: how far the model has read the prompt, while it waits.
  progress?: { processed: number; total: number }
  ending?: TurnEnding
  // Client only: the reply's place in line for the local runtime.
  queue?: { position: number }
  // Client only: the sources an agent turn is preparing, until its next frame.
  preparing?: number
  // Client only: connected plugins an agent turn could not use.
  unavailable_plugins?: UnavailablePlugin[]
}

export type ChatMessage = {
  id: number | string
  role: "user" | "assistant" | "system"
  content: MessageContent
  created_at: string | null
  completed_at: string | null
}

/** A scope as the server keeps it, pruned of sources that are gone, and what it holds now. */
export type ScopeRead = {
  source_scope: SourceScope
  counts: { ready: number; indexing: number; failed: number; removed: number }
}

/** Store the ticks made in a thread between turns, so opening it again shows them. */
export function storeThreadScope(
  threadId: number,
  scope: SourceScope,
  signal?: AbortSignal
): Promise<ScopeRead> {
  return requestJson<ScopeRead>(`/chat/threads/${threadId}/source-scope`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(scope),
    signal,
  })
}

export function listThreads(
  workspaceId: number,
  signal?: AbortSignal
): Promise<ChatThread[]> {
  return requestJson<ChatThread[]>(`/workspaces/${workspaceId}/chat/threads`, {
    signal,
  })
}

/** Every source, which a thread opened without a scope uses anyway. */
const isEverySource = (scope: SourceScope) =>
  scope.all &&
  scope.folder_ids.length === 0 &&
  scope.excluded_folder_ids.length === 0 &&
  scope.document_ids.length === 0 &&
  scope.excluded_document_ids.length === 0

export function createThread(
  workspaceId: number,
  title: string,
  // Null leaves the API to the selected model's default.
  choice: NewChatChoice | null,
  // The new chat's ticks, stored with the thread so they outlive a first
  // message that fails. Every source, or null, leaves the thread its default.
  sourceScope: SourceScope | null,
  signal?: AbortSignal
): Promise<ChatThread> {
  return requestJson<ChatThread>(`/workspaces/${workspaceId}/chat/threads`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      title,
      ...(sourceScope && !isEverySource(sourceScope)
        ? { source_scope: sourceScope }
        : {}),
      ...(choice ? { mode: choice.mode } : {}),
    }),
    signal,
  })
}

export function listMessages(
  threadId: number,
  signal?: AbortSignal
): Promise<ChatMessage[]> {
  return requestJson<ChatMessage[]>(`/chat/threads/${threadId}/messages`, {
    signal,
  })
}

export function deleteThread(
  threadId: number,
  signal?: AbortSignal
): Promise<void> {
  return requestVoid(`/chat/threads/${threadId}`, {
    method: "DELETE",
    signal,
  })
}

export function renameThread(
  threadId: number,
  title: string,
  signal?: AbortSignal
): Promise<ChatThread> {
  return requestJson<ChatThread>(`/chat/threads/${threadId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ title }),
    signal,
  })
}

// The API's cap on `document_ids`; past it the scope alone says what is ticked.
const MAX_DOCUMENT_IDS = 1000

export async function* streamMessage(
  threadId: number,
  text: string,
  images: ImageUpload[],
  documentIds: number[],
  sourceScope: SourceScope | null,
  thinking: boolean,
  reasoning: ReasoningChoice | null,
  retryOf: number | null,
  mentions: readonly ShownMention[],
  signal: AbortSignal
): AsyncGenerator<NumberedEvent> {
  const mentionedSources = mentionedSourcesOf(mentions)
  const response = await request(`/chat/threads/${threadId}/messages`, {
    method: "POST",
    headers: {
      Accept: "text/event-stream",
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      text,
      // The server ignores these when a scope comes with them.
      ...(documentIds.length <= MAX_DOCUMENT_IDS
        ? { document_ids: documentIds }
        : {}),
      ...(sourceScope ? { source_scope: sourceScope } : {}),
      // Only when there are some, so a text turn sends exactly what it did.
      ...(images.length > 0 ? { images } : {}),
      // Only when off, for the same reason: on is the API's default.
      ...(thinking ? {} : { thinking: false }),
      ...(reasoning ? { reasoning } : {}),
      ...(retryOf !== null ? { retry_of: retryOf } : {}),
      ...(mentionedSources ? { mentioned_sources: mentionedSources } : {}),
    }),
    signal,
  })
  if (!response.body) {
    throw new Error("The chat stream did not include a response body.")
  }
  yield* parseNumberedSseStream(response.body)
}

/** A thread's running reply, replayed after frame `after` and then live. */
export async function* followRun(
  threadId: number,
  after: number,
  signal: AbortSignal
): AsyncGenerator<NumberedEvent> {
  const response = await request(
    `/chat/threads/${threadId}/run?after=${after}`,
    { headers: { Accept: "text/event-stream" }, signal }
  )
  if (!response.body) return
  yield* parseNumberedSseStream(response.body)
}

/** End a thread's reply where it is; the API stores what it has. */
export function stopRun(threadId: number): Promise<void> {
  return requestVoid(`/chat/threads/${threadId}/run/stop`, { method: "POST" })
}
