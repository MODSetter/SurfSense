import { requestJson } from "@/lib/api"

export type SearchServer = {
  // Null while no server is named: search is off (ADR 0092).
  url: string | null
  // Searches through WebRouter while no server is named; off with neither.
  webrouter: boolean
}

export const searchServerQueryKey = ["web-search", "server"] as const

export function readSearchServer(signal?: AbortSignal): Promise<SearchServer> {
  return requestJson<SearchServer>("/web-search/server", { signal })
}

/** Null removes the server; WebRouter still answers if it is on. Contacts nothing. */
export function chooseSearchServer(url: string | null): Promise<SearchServer> {
  return requestJson<SearchServer>("/web-search/server", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ url }),
  })
}

/** Contacts nothing: the next search asks about WebRouter's hosts. */
export function chooseWebRouter(on: boolean): Promise<SearchServer> {
  return requestJson<SearchServer>("/web-search/webrouter", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ on }),
  })
}

/** No server and no WebRouter: nothing is sent anywhere. */
export function turnSearchOff(): Promise<SearchServer> {
  return requestJson<SearchServer>("/web-search/off", { method: "POST" })
}
