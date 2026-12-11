import { Button } from "@/components/ui/button"
import { downloadsOriginals } from "@/features/sources/download-original"
import { intl } from "@/i18n/intl"

export function TooLargeNotice({ onOpen }: { onOpen: () => void }) {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-3 p-6 text-center">
      <p className="text-sm font-medium">
        {intl.formatMessage({
          id: "file_viewers_too_large_title",
          defaultMessage: "This file is too large to preview",
        })}
      </p>
      <p className="text-xs text-muted-foreground">
        {intl.formatMessage({
          id: "file_viewers_too_large_body",
          defaultMessage: "Search and chat still read all of it.",
        })}
      </p>
      <Button type="button" variant="secondary" size="sm" onClick={onOpen}>
        {downloadsOriginals()
          ? intl.formatMessage({
              id: "file_viewers_too_large_download_button",
              defaultMessage: "Download file",
            })
          : intl.formatMessage({
              id: "file_viewers_too_large_open_button",
              defaultMessage: "Open file",
            })}
      </Button>
    </div>
  )
}
