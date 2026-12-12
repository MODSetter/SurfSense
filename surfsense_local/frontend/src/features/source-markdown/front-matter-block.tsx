import type { FrontMatterEntry } from "./front-matter"

/** A file's front matter as the metadata it is, not as body text. */
export function FrontMatterBlock({ entries }: { entries: FrontMatterEntry[] }) {
  if (entries.length === 0) return null
  return (
    <dl className="mb-4 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 rounded-md border bg-muted/40 px-3 py-2 font-mono text-xs">
      {entries.map((entry, index) => (
        <div key={`${entry.key}-${index}`} className="contents">
          <dt className="text-muted-foreground">{entry.key}</dt>
          <dd className="min-w-0 wrap-anywhere whitespace-pre-wrap">
            {entry.value}
          </dd>
        </div>
      ))}
    </dl>
  )
}
