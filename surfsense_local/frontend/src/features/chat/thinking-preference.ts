import {
  modelKey,
  type ModelSelection,
  type ReasoningChoice,
} from "@/features/models/selection/api"

export const THINKING_KEY = "surfsense:chat-thinking:v1"
export const REASONING_KEY = "surfsense:chat-reasoning:v1"

/** Only the local runtime has a way to be told not to think. */
export function canSkipThinking(model: ModelSelection | null | undefined) {
  return model?.provider === "llamacpp"
}

// The choice a failed write could not store, so the switch and the next
// request still agree for as long as the window lives.
let unsaved: boolean | null = null
let unsavedReasoning: Record<string, ReasoningChoice | null> = {}

export function readThinkingOn() {
  if (unsaved !== null) return unsaved
  try {
    return localStorage.getItem(THINKING_KEY) !== "off"
  } catch {
    return true
  }
}

export function writeThinkingOn(on: boolean) {
  try {
    localStorage.setItem(THINKING_KEY, on ? "on" : "off")
    unsaved = null
  } catch {
    // Private browsing and full disks throw.
    unsaved = on
  }
}

export function effortValues(model: ModelSelection | null | undefined) {
  return (
    model?.reasoning_options?.find((control) => control.kind === "effort")
      ?.values ?? []
  )
}

export function readReasoningChoice(
  model: ModelSelection | null | undefined
): ReasoningChoice | null {
  if (!model) return null
  const key = modelKey(model)
  if (key in unsavedReasoning) {
    return supportedReasoningChoice(model, unsavedReasoning[key])
  }
  try {
    const stored = JSON.parse(localStorage.getItem(REASONING_KEY) ?? "{}")
    return supportedReasoningChoice(model, stored[key])
  } catch {
    return null
  }
}

export function writeReasoningChoice(
  model: ModelSelection,
  choice: ReasoningChoice | null
) {
  const key = modelKey(model)
  let stored: Record<string, ReasoningChoice> = {}
  try {
    const parsed = JSON.parse(localStorage.getItem(REASONING_KEY) ?? "{}")
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
      stored = parsed
    }
  } catch {
    stored = {}
  }
  if (choice === null) delete stored[key]
  else stored[key] = choice
  try {
    localStorage.setItem(REASONING_KEY, JSON.stringify(stored))
    delete unsavedReasoning[key]
  } catch {
    unsavedReasoning = { ...unsavedReasoning, [key]: choice }
  }
}

function isReasoningChoice(value: unknown): value is ReasoningChoice {
  if (!value || typeof value !== "object") return false
  const choice = value as Record<string, unknown>
  return (
    (choice.kind === "effort" && typeof choice.value === "string") ||
    (choice.kind === "toggle" && typeof choice.value === "boolean")
  )
}

function supportedReasoningChoice(
  model: ModelSelection,
  value: unknown
): ReasoningChoice | null {
  if (!isReasoningChoice(value)) return null
  if (value.kind === "effort") {
    return effortValues(model).includes(value.value) ? value : null
  }
  const toggle = model.reasoning_options?.find(
    (control) => control.kind === "toggle"
  )
  return toggle ? value : null
}
