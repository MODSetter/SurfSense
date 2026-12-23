/** A file's own text, as stored: read-only, monospaced, wrapped. */
export function RawText({ text }: { text: string }) {
  return (
    <pre className="p-4 font-mono text-xs leading-5 wrap-anywhere whitespace-pre-wrap">
      {text}
    </pre>
  )
}
