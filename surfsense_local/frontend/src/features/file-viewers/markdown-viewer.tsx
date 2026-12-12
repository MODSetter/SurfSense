import { useState } from "react"

import { Spinner } from "@/components/ui/spinner"
import { SourceMarkdown } from "@/features/source-markdown/source-markdown"

import { LoadFailedNotice } from "./load-failed-notice"
import { RawText } from "./raw-text"
import type { FileViewerProps } from "./registry"
import { SourceToggle } from "./source-toggle"
import { TooLargeNotice } from "./too-large-notice"
import { useOriginalText } from "./use-original-text"

// Streamdown parses a document in one synchronous pass; 1 MiB is about 300
// pages of prose. Not benchmarked: lower it if the rail stalls below it.
export const MAX_MARKDOWN_PREVIEW_BYTES = 1024 * 1024

export function MarkdownViewer({
  url,
  actionsContainer,
  onOpen,
}: FileViewerProps) {
  const [retryKey, setRetryKey] = useState(0)
  const [showingSource, setShowingSource] = useState(false)
  const original = useOriginalText(url, MAX_MARKDOWN_PREVIEW_BYTES, retryKey)

  switch (original.state) {
    case "loading":
      return (
        <div className="flex h-full items-center justify-center text-muted-foreground">
          <Spinner className="size-6" />
        </div>
      )
    case "failed":
      return (
        <LoadFailedNotice
          status={original.status}
          onRetry={() => setRetryKey((key) => key + 1)}
        />
      )
    case "too-large":
      return <TooLargeNotice onOpen={onOpen} />
    case "ready":
      return (
        <div className="h-full overflow-auto">
          <SourceToggle
            showingSource={showingSource}
            onChange={setShowingSource}
            container={actionsContainer}
          />
          {showingSource ? (
            <RawText text={original.text} />
          ) : (
            <div className="p-4">
              <SourceMarkdown markdown={original.text} />
            </div>
          )}
        </div>
      )
  }
}
