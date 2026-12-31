import { useEffect, useState } from "react"

export type OriginalText =
  | { state: "loading" }
  | { state: "failed"; status: number | null }
  | { state: "too-large"; sizeBytes: number }
  | { state: "ready"; text: string }

/** A text original's content, refused above `maxBytes` so one oversized file
 *  cannot stall the rail. The source is still indexed either way. */
export function useOriginalText(
  url: string,
  maxBytes: number,
  retryKey = 0
): OriginalText {
  const [result, setResult] = useState<{ key: string; value: OriginalText }>()
  const key = `${url}#${retryKey}`

  useEffect(() => {
    const controller = new AbortController()
    void (async () => {
      let value: OriginalText
      try {
        const response = await fetch(url, { signal: controller.signal })
        if (!response.ok) {
          value = { state: "failed", status: response.status }
        } else {
          const declared = Number(response.headers.get("content-length"))
          if (declared > maxBytes) {
            void response.body?.cancel()
            value = { state: "too-large", sizeBytes: declared }
          } else {
            const bytes = await response.arrayBuffer()
            value =
              bytes.byteLength > maxBytes
                ? { state: "too-large", sizeBytes: bytes.byteLength }
                : { state: "ready", text: new TextDecoder().decode(bytes) }
          }
        }
      } catch {
        if (controller.signal.aborted) return
        value = { state: "failed", status: null }
      }
      setResult({ key, value })
    })()
    return () => controller.abort()
  }, [url, maxBytes, key])

  return result?.key === key ? result.value : { state: "loading" }
}
