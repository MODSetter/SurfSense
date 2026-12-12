import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useState } from "react"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { CheckIcon, CopyIcon, ShareIcon } from "@/components/ui/icons"
import { Input } from "@/components/ui/input"
import { Spinner } from "@/components/ui/spinner"
import { useCopyToClipboard } from "@/features/about/use-copy-to-clipboard"
import { intl } from "@/i18n/intl"

import {
  artifactShareUrl,
  createArtifactShare,
  readArtifactShare,
  revokeArtifactShare,
  type ArtifactShare,
} from "./api"
import { studioKeys } from "./query-keys"
import { translatedStudioError } from "./studio-error-text"

const NOT_SHARED: ArtifactShare = {
  shared: false,
  token: null,
  path: null,
  created_at: null,
  expires_at: null,
}

/** A share action for one artifact version, and the link it minted. */
export function ShareButton({ artifactId }: { artifactId: number }) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <Button
        variant="secondary"
        size="icon-sm"
        aria-label={intl.formatMessage({
          id: "studio_share_button_aria",
          defaultMessage: "Share",
        })}
        onClick={() => setOpen(true)}
      >
        <ShareIcon />
      </Button>
      <ShareDialog artifactId={artifactId} open={open} onOpenChange={setOpen} />
    </>
  )
}

export function ShareDialog({
  artifactId,
  open,
  onOpenChange,
}: {
  artifactId: number
  open: boolean
  onOpenChange: (open: boolean) => void
}) {
  const queryClient = useQueryClient()
  const [copyFailedFor, setCopyFailedFor] = useState<string | null>(null)
  const key = studioKeys.share(artifactId)
  const shareQuery = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => readArtifactShare(artifactId, signal),
    enabled: open,
  })
  // The id travels as a variable: a request that outlives a switch of artifact
  // must still write the cache entry it was started for.
  const rotate = useMutation({
    mutationFn: (id: number) => createArtifactShare(id),
    onSuccess: (share, id) =>
      queryClient.setQueryData(studioKeys.share(id), share),
  })
  const stop = useMutation({
    mutationFn: (id: number) => revokeArtifactShare(id),
    onSuccess: (_, id) =>
      queryClient.setQueryData(studioKeys.share(id), NOT_SHARED),
  })
  // A refusal from an earlier opening should not greet the next one.
  const handleOpenChange = (next: boolean) => {
    if (!next) {
      rotate.reset()
      stop.reset()
      setCopyFailedFor(null)
    }
    onOpenChange(next)
  }

  const share = shareQuery.data ?? NOT_SHARED
  const link = share.shared && share.path ? artifactShareUrl(share.path) : null
  const { copied, copy } = useCopyToClipboard(link ?? "")
  const copyFailed = link !== null && copyFailedFor === link
  const handleCopy = async () => {
    setCopyFailedFor(null)
    try {
      await copy()
    } catch {
      setCopyFailedFor(link)
    }
  }
  const error = rotate.error ?? stop.error
  const busy = rotate.isPending || stop.isPending
  const localOnly = link !== null && isLoopback(link)

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader className="select-none">
          <DialogTitle>
            {intl.formatMessage({
              id: "studio_share_title",
              defaultMessage: "Share artifact",
            })}
          </DialogTitle>
          <DialogDescription>
            {intl.formatMessage({
              id: "studio_share_body",
              defaultMessage:
                "Anyone with the link can view a read-only copy of this artifact. Your sources, chats and other artifacts stay private.",
            })}
          </DialogDescription>
        </DialogHeader>

        {shareQuery.isPending ? (
          <div className="flex justify-center py-4">
            <Spinner />
          </div>
        ) : share.shared && link ? (
          <div className="space-y-3">
            <div className="space-y-1.5">
              <p className="text-xs font-medium text-muted-foreground">
                {intl.formatMessage({
                  id: "studio_share_link_label",
                  defaultMessage: "Public link",
                })}
              </p>
              <div className="flex gap-2">
                <Input
                  readOnly
                  value={link}
                  onFocus={(event) => event.currentTarget.select()}
                  className="font-mono text-xs"
                  aria-label={intl.formatMessage({
                    id: "studio_share_link_label",
                    defaultMessage: "Public link",
                  })}
                />
                <Button
                  variant="secondary"
                  onClick={() => void handleCopy()}
                  disabled={busy}
                >
                  {copied ? (
                    <CheckIcon data-icon="inline-start" />
                  ) : (
                    <CopyIcon data-icon="inline-start" />
                  )}
                  {copied
                    ? intl.formatMessage({
                        id: "studio_share_copied_button",
                        defaultMessage: "Copied",
                      })
                    : intl.formatMessage({
                        id: "studio_share_copy_button",
                        defaultMessage: "Copy link",
                      })}
                </Button>
              </div>
              {copyFailed ? (
                <p className="text-xs text-destructive">
                  {intl.formatMessage({
                    id: "studio_share_copy_error",
                    defaultMessage:
                      "Could not copy the link. Select it and copy it yourself.",
                  })}
                </p>
              ) : null}
            </div>
            {localOnly ? (
              <p className="rounded-lg bg-muted px-3 py-2 text-xs text-muted-foreground">
                {intl.formatMessage({
                  id: "studio_share_local_only_body",
                  defaultMessage:
                    "This link points to this computer: it opens only on this computer, and only while SurfSense is running.",
                })}
              </p>
            ) : null}
            <div className="flex flex-wrap justify-between gap-2">
              <Button
                variant="outline"
                onClick={() => rotate.mutate(artifactId)}
                disabled={busy}
              >
                {rotate.isPending ? <Spinner /> : null}
                {intl.formatMessage({
                  id: "studio_share_replace_button",
                  defaultMessage: "Replace link",
                })}
              </Button>
              <Button
                variant="destructive"
                onClick={() => stop.mutate(artifactId)}
                disabled={busy}
              >
                {stop.isPending ? <Spinner /> : null}
                {intl.formatMessage({
                  id: "studio_share_stop_button",
                  defaultMessage: "Stop sharing",
                })}
              </Button>
            </div>
          </div>
        ) : shareQuery.isError ? (
          <div className="space-y-3">
            <p className="text-xs text-destructive">
              {intl.formatMessage({
                id: "studio_share_read_error",
                defaultMessage:
                  "Could not read the link. Retry so you don’t replace a link that may already exist.",
              })}
            </p>
            <Button
              variant="secondary"
              onClick={() => void shareQuery.refetch()}
              disabled={shareQuery.isFetching}
            >
              {shareQuery.isFetching ? <Spinner /> : null}
              {intl.formatMessage({
                id: "studio_share_retry_button",
                defaultMessage: "Retry",
              })}
            </Button>
          </div>
        ) : (
          <Button
            className="w-full"
            onClick={() => rotate.mutate(artifactId)}
            disabled={busy}
          >
            {rotate.isPending ? (
              <Spinner />
            ) : (
              <ShareIcon data-icon="inline-start" />
            )}
            {intl.formatMessage({
              id: "studio_share_create_button",
              defaultMessage: "Create link",
            })}
          </Button>
        )}

        {error ? (
          <p className="text-xs text-destructive">
            {translatedStudioError(error) ??
              (error instanceof Error
                ? error.message
                : intl.formatMessage({
                    id: "studio_share_error",
                    defaultMessage: "Could not update the link.",
                  }))}
          </p>
        ) : null}
      </DialogContent>
    </Dialog>
  )
}

/** A link only this machine can answer: never present it as externally reachable. */
function isLoopback(link: string): boolean {
  try {
    const host = new URL(link).hostname.replace(/^\[|\]$/g, "")
    return (
      host === "localhost" ||
      host === "127.0.0.1" ||
      host === "::1" ||
      host.endsWith(".localhost")
    )
  } catch {
    return false
  }
}
