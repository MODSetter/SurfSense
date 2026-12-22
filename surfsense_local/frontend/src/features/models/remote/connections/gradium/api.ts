import { requestJson } from "@/lib/api"

import type { ModelType } from "../../../model-type"
import type { Connection } from "../api"

/** Whether a slot offers Gradium, decided by the backend. */
export type GradiumOptionRead = { serves: ModelType[] }

/** Where Gradium's voices are picked; the one Gradium page `external-url.ts` lets through. */
export const GRADIUM_STUDIO_URL = "https://studio.gradium.ai/"

export const gradiumOptionQueryKey = ["gradium-option"] as const

export function getGradiumOption(
  signal?: AbortSignal
): Promise<GradiumOptionRead> {
  return requestJson<GradiumOptionRead>("/llm/connections/gradium", {
    signal,
  })
}

/** Its address is Gradium's, not the user's; the key is checked when it voices. */
export function connectGradium(body: {
  label: string
  api_key: string
}): Promise<Connection> {
  return requestJson<Connection>("/llm/connections/gradium", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  })
}
