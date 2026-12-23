import { Button } from "@/components/ui/button"
import { intl } from "@/i18n/intl"

export function LoadFailedNotice({
  status,
  onRetry,
}: {
  status: number | null
  onRetry: () => void
}) {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-3 p-6 text-center">
      <p className="text-sm font-medium">
        {intl.formatMessage({
          id: "file_viewers_text_error_title",
          defaultMessage: "Couldn’t load this file",
        })}
      </p>
      {status !== null ? (
        <p className="text-xs text-muted-foreground">
          {intl.formatMessage(
            {
              id: "file_viewers_text_error_status",
              defaultMessage: "The server returned {status}.",
            },
            { status: String(status) }
          )}
        </p>
      ) : null}
      <Button type="button" variant="secondary" size="sm" onClick={onRetry}>
        {intl.formatMessage({
          id: "file_viewers_text_retry_button",
          defaultMessage: "Try again",
        })}
      </Button>
    </div>
  )
}
