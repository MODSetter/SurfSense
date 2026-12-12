import { useEffect, useState } from "react"

// Long enough to read the confirmation, short enough that a second copy is not blocked.
const COPIED_MS = 2000

export function useCopyToClipboard(text: string) {
  // Remember the text, not a flag: a confirmation must never describe a newer
  // value than the one on the clipboard.
  const [copiedText, setCopiedText] = useState<string | null>(null)

  useEffect(() => {
    if (copiedText === null) return
    const timer = window.setTimeout(() => setCopiedText(null), COPIED_MS)
    return () => window.clearTimeout(timer)
  }, [copiedText])

  const copy = async () => {
    await navigator.clipboard.writeText(text)
    setCopiedText(text)
  }

  return { copied: copiedText === text, copy }
}
