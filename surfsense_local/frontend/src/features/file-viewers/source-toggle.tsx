import { createPortal } from "react-dom"

import { Button } from "@/components/ui/button"
import { intl } from "@/i18n/intl"

/** Switches a rendered original to its raw text, in the rail's header. */
export function SourceToggle({
  showingSource,
  onChange,
  container,
}: {
  showingSource: boolean
  onChange: (showingSource: boolean) => void
  container: HTMLElement | null
}) {
  if (!container) return null
  return createPortal(
    <Button
      type="button"
      variant={showingSource ? "secondary" : "ghost"}
      size="sm"
      className="h-6 px-1.5 text-[11px]"
      aria-pressed={showingSource}
      onClick={() => onChange(!showingSource)}
    >
      {intl.formatMessage({
        id: "file_viewers_source_toggle_button",
        defaultMessage: "Source",
      })}
    </Button>,
    container
  )
}
