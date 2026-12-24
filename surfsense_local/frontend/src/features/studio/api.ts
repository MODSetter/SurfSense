import { apiUrl, requestJson, requestVoid } from "@/lib/api"
import type { DocumentStatus } from "@/features/sources/api"
import type { SourceScope } from "@/features/sources/tree/scope-state"
import type { ModelType } from "@/features/models/model-type"

export type StudioFormat = {
  key: string
  label: string
  requires_model_types: ModelType[]
  available: boolean
  unavailable_reason: string | null
  // The reason as a code this app has its own text for; absent from older data.
  unavailable_code?: string | null
}

/** Where an artifact sits in its document's line of versions. Each version is
 *  its own artifact; the first one is the root (07-create-and-edit-mvp). */
export type ArtifactVersion = {
  root_id: number
  number: number
  parent_id: number | null
}

export type Artifact = {
  id: number
  document_id: number
  format: string
  generation: number
  title: string
  status: DocumentStatus
  error_message: string | null
  created_at: string
  updated_at: string
  /** Null for an artifact made in one go, with no versions. */
  version: ArtifactVersion | null
  /** What the artifact is rendered from, kept so an edit can change it. */
  spec_kind: "python" | "markdown" | "html" | null
  /** A ready Word or PDF version Studio made, or a web page a model wrote
   *  there, which Refine may rewrite. */
  refinable: boolean
  /** A ready image or infographic, whose picture the Edit box may change. */
  image_editable: boolean
}

export type ArtifactFile = {
  role: "primary" | "preview"
  mime_type: string
  size_bytes: number
  original_filename: string
}

export type QuizMode = "all" | "missed"

// A quiz run in progress, persisted server-side keyed to the artifact's own
// generation (see backend/modules/artifacts/quiz_progress.py) — a local
// install has one user, so unlike a multi-tenant equivalent this needs no
// per-user scoping.
export type QuizState = {
  generation: number
  mode: QuizMode
  active_question_indices: number[]
  answers: Record<string, number>
  skipped_question_indices: number[]
}

export type FlashcardMark = "good" | "again"

// A flashcard deck's study progress, persisted server-side the same way as
// QuizState — see backend/modules/artifacts/flashcard_progress.py.
export type FlashcardState = {
  generation: number
  marks: Record<string, FlashcardMark>
  order: number[]
}

/** What a revised copy of the user's file came from and holds. `counts` are
 *  a Word version's tracked changes and comments, null for a workbook or a
 *  deck; `applied` is null for a version that accepted or rejected all. */
export type Revision = {
  derived_from_document_id: number | null
  source_name: string
  counts: { changes: number; comments: number } | null
  applied: number | null
}

export type ArtifactDetail = Artifact & {
  content: string | null
  files: ArtifactFile[]
  quiz_state: QuizState | null
  flashcard_state: FlashcardState | null
  /** Absent from an older backend, null for anything but a revised copy. */
  revision?: Revision | null
}

/** Only a Word copy holds tracked changes, comments and a clean file. */
export function isWordCopy(revision: Revision): boolean {
  return revision.source_name.toLowerCase().endsWith(".docx")
}

/** Only a workbook copy can be a job run's. */
export function isWorkbookCopy(revision: Revision): boolean {
  return /\.xls[xm]$/i.test(revision.source_name)
}

export type RevisionDecision = "accept_all" | "reject_all"
export type RevisedCopyVariant = "changes" | "clean"

export type StudioJobCreate = {
  format: string
  document_ids: number[]
  // What the server resolves into the job's sources, folders included.
  source_scope?: SourceScope
  prompt?: string
  options?: PodcastBrief | ComicOptions
}

/** A comic job's options, checked by the server against its kinds (modules/artifacts/comic/). */
export type ComicOptions = {
  kind: string
  pages: number
}

export const PODCAST_STYLES = [
  "conversational",
  "interview",
  "debate",
  "monologue",
  "narrative",
] as const
export const PODCAST_ROLES = [
  "host",
  "cohost",
  "guest",
  "expert",
  "narrator",
] as const
export const PODCAST_DURATIONS = ["short", "standard", "long"] as const
export const MAX_SPEAKERS = 6

export type PodcastSpeaker = {
  name: string
  role: (typeof PODCAST_ROLES)[number]
  voice: string
}

export type PodcastBrief = {
  language: string
  style: (typeof PODCAST_STYLES)[number]
  duration: (typeof PODCAST_DURATIONS)[number]
  speakers: PodcastSpeaker[]
}

export const VOICE_GENDERS = ["female", "male"] as const

/** One voice, and the languages it speaks: every one of the model's for a
 *  Supertonic voice. `gender` is null where the provider never states it. */
export type Voice = {
  id: string
  label: string
  gender: (typeof VOICE_GENDERS)[number] | null
  languages: string[]
}

/** Where a brief's voices come from: the local model's roster, the server's
 *  own list, or the ones the user added for a server model. */
export type VoicesSource = "local" | "server" | "published" | "saved"

/** `list_failed` carries the server's own words; the interface words the other. */
export type VoicesProblem = {
  code: "no_usable_voices" | "list_failed"
  message: string
}

/** The server that voices a podcast. */
export type VoicedBy = {
  server: string
  model: string
  /** Where the user picks voices to add, when the server lists none. */
  voices_page?: string | null
}

/** The brief to review. `voices` is empty only for a server model with none
 *  added yet; `languages` is what the brief may use. */
export type OpenedBrief = {
  brief: PodcastBrief
  voices: Voice[]
  voices_source: VoicesSource
  voiced_by: VoicedBy | null
  languages: string[]
  /** Why a server model has no voices, when it is not simply that it lists none. */
  problem?: VoicesProblem | null
  /** The most speakers its model voices: three on Gradium. */
  max_speakers: number
}

export function readPodcastBrief(
  workspaceId: number,
  signal?: AbortSignal
): Promise<OpenedBrief> {
  return requestJson(`/workspaces/${workspaceId}/studio/podcast/brief`, {
    signal,
  })
}

export function listFormats(
  workspaceId: number,
  signal?: AbortSignal
): Promise<StudioFormat[]> {
  return requestJson<StudioFormat[]>(
    `/workspaces/${workspaceId}/studio/formats`,
    { signal }
  )
}

export function listArtifacts(
  workspaceId: number,
  signal?: AbortSignal
): Promise<Artifact[]> {
  return requestJson<Artifact[]>(`/workspaces/${workspaceId}/artifacts`, {
    signal,
  })
}

export function createJob(
  workspaceId: number,
  body: StudioJobCreate,
  signal?: AbortSignal
): Promise<Artifact> {
  return requestJson<Artifact>(`/workspaces/${workspaceId}/studio/jobs`, {
    method: "POST",
    body: JSON.stringify(body),
    headers: { "Content-Type": "application/json" },
    signal,
  })
}

export function readArtifact(
  artifactId: number,
  signal?: AbortSignal
): Promise<ArtifactDetail> {
  return requestJson<ArtifactDetail>(`/artifacts/${artifactId}`, { signal })
}

// Also the retry a failed artifact offers: same job, same sources, run again.
export function regenerateArtifact(
  artifactId: number,
  signal?: AbortSignal
): Promise<Artifact> {
  return requestJson<Artifact>(`/artifacts/${artifactId}/regenerate`, {
    method: "POST",
    signal,
  })
}

/** Makes the next version of a document from its spec rewritten to the
 *  instruction; the answer is that version, still running. */
export function refineArtifact(
  artifactId: number,
  instruction: string,
  signal?: AbortSignal
): Promise<Artifact> {
  return requestJson<Artifact>(`/artifacts/${artifactId}/refine`, {
    method: "POST",
    body: JSON.stringify({ instruction }),
    headers: { "Content-Type": "application/json" },
    signal,
  })
}

/** Makes the next version of an image or infographic: its picture, edited
 *  to the instruction; the answer is that version, still running. */
export function editImageArtifact(
  artifactId: number,
  instruction: string,
  signal?: AbortSignal
): Promise<Artifact> {
  return requestJson<Artifact>(`/artifacts/${artifactId}/image-edit`, {
    method: "POST",
    body: JSON.stringify({ instruction }),
    headers: { "Content-Type": "application/json" },
    signal,
  })
}

/** Makes a revised copy's next version with every tracked change accepted or
 *  rejected; the answer is that version, still running. */
export function decideAllRevisions(
  artifactId: number,
  decision: RevisionDecision,
  signal?: AbortSignal
): Promise<Artifact> {
  const path = decision === "accept_all" ? "accept-all" : "reject-all"
  return requestJson<Artifact>(`/artifacts/${artifactId}/revisions/${path}`, {
    method: "POST",
    signal,
  })
}

export function cancelArtifact(
  artifactId: number,
  signal?: AbortSignal
): Promise<Artifact> {
  return requestJson<Artifact>(`/artifacts/${artifactId}/cancel`, {
    method: "POST",
    signal,
  })
}

export function deleteArtifact(
  artifactId: number,
  signal?: AbortSignal
): Promise<void> {
  return requestVoid(`/artifacts/${artifactId}`, { method: "DELETE", signal })
}

// The parsed body of a JSON primary (a flashcard deck, a quiz).
export function readArtifactFile<T>(
  artifactId: number,
  signal?: AbortSignal
): Promise<T> {
  return requestJson<T>(`/artifacts/${artifactId}/files/primary`, { signal })
}

export function answerQuizQuestion(
  artifactId: number,
  body: { question_index: number; selected_option_index: number },
  signal?: AbortSignal
): Promise<QuizState> {
  return requestJson<QuizState>(`/artifacts/${artifactId}/quiz-state/answer`, {
    method: "PUT",
    body: JSON.stringify(body),
    headers: { "Content-Type": "application/json" },
    signal,
  })
}

export function skipQuizQuestion(
  artifactId: number,
  body: { question_index: number },
  signal?: AbortSignal
): Promise<QuizState> {
  return requestJson<QuizState>(`/artifacts/${artifactId}/quiz-state/skip`, {
    method: "PUT",
    body: JSON.stringify(body),
    headers: { "Content-Type": "application/json" },
    signal,
  })
}

export function retakeQuiz(
  artifactId: number,
  body: { mode: QuizMode },
  signal?: AbortSignal
): Promise<QuizState> {
  return requestJson<QuizState>(`/artifacts/${artifactId}/quiz-state/retake`, {
    method: "PUT",
    body: JSON.stringify(body),
    headers: { "Content-Type": "application/json" },
    signal,
  })
}

export function markFlashcard(
  artifactId: number,
  body: { card_index: number; mark: FlashcardMark | null },
  signal?: AbortSignal
): Promise<FlashcardState> {
  return requestJson<FlashcardState>(
    `/artifacts/${artifactId}/flashcard-state/mark`,
    {
      method: "PUT",
      body: JSON.stringify(body),
      headers: { "Content-Type": "application/json" },
      signal,
    }
  )
}

export function resetFlashcardProgress(
  artifactId: number,
  signal?: AbortSignal
): Promise<FlashcardState> {
  return requestJson<FlashcardState>(
    `/artifacts/${artifactId}/flashcard-state/reset`,
    { method: "PUT", signal }
  )
}

export function reorderFlashcards(
  artifactId: number,
  body: { order: number[] },
  signal?: AbortSignal
): Promise<FlashcardState> {
  return requestJson<FlashcardState>(
    `/artifacts/${artifactId}/flashcard-state/order`,
    {
      method: "PUT",
      body: JSON.stringify(body),
      headers: { "Content-Type": "application/json" },
      signal,
    }
  )
}

// A plain URL for <a>/<img>/<audio>, which need the absolute sidecar address the
// fetch helper injects itself.
/** The generation is in the URL so a regenerated file is a new resource: an
 *  `<img>` or `<audio>` would otherwise keep showing the cached one. */
export function fileUrl(
  artifactId: number,
  role: ArtifactFile["role"],
  generation: number
): string {
  return apiUrl(
    `/artifacts/${artifactId}/files/${role}?generation=${generation}`
  )
}

export type ArtifactShare = {
  shared: boolean
  token: string | null
  path: string | null
  created_at: string | null
  expires_at: string | null
}

export function readArtifactShare(
  artifactId: number,
  signal?: AbortSignal
): Promise<ArtifactShare> {
  return requestJson<ArtifactShare>(`/artifacts/${artifactId}/share`, {
    signal,
  })
}

export function createArtifactShare(
  artifactId: number,
  signal?: AbortSignal
): Promise<ArtifactShare> {
  return requestJson<ArtifactShare>(`/artifacts/${artifactId}/share`, {
    method: "POST",
    signal,
  })
}

export function revokeArtifactShare(
  artifactId: number,
  signal?: AbortSignal
): Promise<void> {
  return requestVoid(`/artifacts/${artifactId}/share`, {
    method: "DELETE",
    signal,
  })
}

/** The absolute public address for a share path, on the API's own origin. */
export function artifactShareUrl(path: string): string {
  const url = apiUrl(path)
  return /^https?:\/\//.test(url)
    ? url
    : new URL(url, window.location.origin).toString()
}

/** The same file, sent as an attachment. The API is another origin than the
 *  app's window, where a link's `download` attribute is ignored and the file
 *  would open in a window instead of being saved. */
export function downloadUrl(
  artifactId: number,
  role: ArtifactFile["role"]
): string {
  return apiUrl(`/artifacts/${artifactId}/files/${role}?download=1`)
}

/** A revised copy's file as an attachment, named after the user's file with
 *  `suffix`, which the API cannot translate: "MSA (revised v2).docx". */
export function revisedCopyDownloadUrl(
  artifactId: number,
  variant: RevisedCopyVariant,
  suffix: string
): string {
  const query = new URLSearchParams({ variant, suffix })
  return apiUrl(`/artifacts/${artifactId}/revised-copy/download?${query}`)
}
