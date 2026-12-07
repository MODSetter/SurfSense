import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useId, useState, type SubmitEvent } from "react"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Switch } from "@/components/ui/switch"
import { intl } from "@/i18n/intl"
import { ApiError } from "@/lib/api"

import {
  chooseSearchServer,
  chooseWebRouter,
  readSearchServer,
  searchServerQueryKey,
  turnSearchOff,
} from "./search-server-api"

// One write at a time: each answers with the whole setting, so a slower earlier one
// would otherwise show what a later one, such as Turn search off, replaced.
const settingsWrites = { id: "web-search-settings" }

/** Settings › Network: the SearXNG server Add from the web searches with, or WebRouter. */
export function SearchServerSetting() {
  const headingId = useId()
  const webRouterId = useId()
  const queryClient = useQueryClient()
  const server = useQuery({
    queryKey: searchServerQueryKey,
    queryFn: ({ signal }) => readSearchServer(signal),
  })
  // Null until the user types; then the field shows what they typed.
  const [draft, setDraft] = useState<string | null>(null)
  const choose = useMutation({
    scope: settingsWrites,
    mutationFn: chooseSearchServer,
    onSuccess: (chosen) => {
      queryClient.setQueryData(searchServerQueryKey, chosen)
      setDraft(null)
    },
  })
  const switchWebRouter = useMutation({
    scope: settingsWrites,
    mutationFn: chooseWebRouter,
    onSuccess: (chosen) =>
      queryClient.setQueryData(searchServerQueryKey, chosen),
  })
  // Clearing only the server would leave WebRouter answering in its place.
  const stop = useMutation({
    scope: settingsWrites,
    mutationFn: turnSearchOff,
    onSuccess: (chosen) => {
      queryClient.setQueryData(searchServerQueryKey, chosen)
      setDraft(null)
    },
  })
  const saved = server.data?.url ?? ""
  const searching = Boolean(saved) || (server.data?.webrouter ?? false)
  const shown = draft ?? saved

  const save = (event: SubmitEvent) => {
    event.preventDefault()
    choose.mutate(shown.trim() || null)
  }

  return (
    <div className="mt-8 flex flex-col gap-3">
      <div className="flex flex-col gap-1">
        <h3 id={headingId} className="text-sm font-medium">
          {intl.formatMessage({
            id: "sources_search_server_title",
            defaultMessage: "Web search",
          })}
        </h3>
        <p className="text-sm text-pretty text-muted-foreground">
          {intl.formatMessage({
            id: "sources_search_server_body",
            defaultMessage:
              "Add from the web and the agent search through a SearXNG server you name, such as your organization’s or your own, or through WebRouter. Search is off until you choose one; links you paste still open.",
          })}
        </p>
      </div>
      <form className="flex gap-2" onSubmit={save}>
        <Input
          aria-labelledby={headingId}
          value={shown}
          onChange={(event) => setDraft(event.target.value)}
        />
        <Button
          type="submit"
          disabled={shown.trim() === saved || choose.isPending}
        >
          {intl.formatMessage({
            id: "sources_search_server_save_button",
            defaultMessage: "Save",
          })}
        </Button>
        {searching ? (
          <Button
            type="button"
            variant="outline"
            disabled={choose.isPending || stop.isPending}
            onClick={() => stop.mutate()}
          >
            {intl.formatMessage({
              id: "sources_search_server_off_button",
              defaultMessage: "Turn search off",
            })}
          </Button>
        ) : null}
      </form>
      {stop.isError ? (
        <p role="alert" className="text-sm text-destructive">
          {intl.formatMessage({
            id: "sources_search_off_error",
            defaultMessage: "Couldn’t turn search off. Try again.",
          })}
        </p>
      ) : null}
      {choose.isError ? (
        <p role="alert" className="text-sm text-destructive">
          {/* Only the API's address check answers 422; a good address can fail too. */}
          {choose.error instanceof ApiError && choose.error.status === 422
            ? intl.formatMessage({
                id: "sources_search_server_invalid_error",
                defaultMessage:
                  "Enter the server’s address, starting with https:// or http://.",
              })
            : intl.formatMessage({
                id: "sources_search_server_save_error",
                defaultMessage: "Couldn’t save the search server. Try again.",
              })}
        </p>
      ) : null}
      <div className="flex items-start gap-3">
        <Switch
          aria-labelledby={webRouterId}
          className="mt-0.5"
          checked={server.data?.webrouter ?? false}
          disabled={!server.data || switchWebRouter.isPending}
          onCheckedChange={(on) => switchWebRouter.mutate(on)}
        />
        <div className="flex flex-col gap-1">
          <span id={webRouterId} className="text-sm font-medium">
            {intl.formatMessage({
              id: "sources_search_webrouter_label",
              defaultMessage: "Search through WebRouter",
            })}
          </span>
          <p className="text-sm text-pretty text-muted-foreground">
            {intl.formatMessage({
              id: "sources_search_webrouter_body",
              defaultMessage:
                "With no server named, searches go through WebRouter to free search services, one at a time until one returns results. No key, no server to run. You’re asked before searches go to a service you haven’t allowed yet. A server you name is always used instead.",
            })}
          </p>
        </div>
      </div>
      {switchWebRouter.isError ? (
        <p role="alert" className="text-sm text-destructive">
          {intl.formatMessage({
            id: "sources_search_webrouter_save_error",
            defaultMessage: "Couldn’t change WebRouter search. Try again.",
          })}
        </p>
      ) : null}
      <p className="text-xs text-pretty text-muted-foreground">
        {intl.formatMessage({
          id: "sources_search_server_json_body",
          defaultMessage:
            "The server must answer in JSON: its settings.yml lists json under search.formats.",
        })}
      </p>
    </div>
  )
}
