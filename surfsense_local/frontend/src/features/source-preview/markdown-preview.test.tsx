import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"

import { MAX_MARKDOWN_PREVIEW_BYTES } from "@/features/file-viewers/markdown-viewer"
import { render } from "@/test-utils"

import { SourcePreviewPanel } from "./source-preview-panel"

const NOTES_MD = {
  id: 9,
  title: "notes.md",
  document_type: "FILE" as const,
  mime_type: "text/markdown",
  status: "ready" as const,
  error_message: null,
  created_at: "2026-12-04T00:00:00Z",
  updated_at: "2026-12-04T00:00:00Z",
  folder_id: 1,
}

const TEXT =
  "# Week 3\n\n```julia\nprintln(42)\n```\n\n![plot](https://example.com/p.png)\n"

function serving(body: string) {
  const fetchMock = vi.fn<(input: RequestInfo | URL) => Promise<Response>>(
    async () => new Response(body, { status: 200 })
  )
  vi.stubGlobal("fetch", fetchMock)
  return fetchMock
}

function preview(onOpen = vi.fn()) {
  return render(
    <SourcePreviewPanel
      workspaceId={1}
      document={NOTES_MD}
      onOpen={onOpen}
      onClose={vi.fn()}
    />
  )
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe("previewing a Markdown source", () => {
  it("renders it, and fetches nothing but the original", async () => {
    const fetchMock = serving(TEXT)
    preview()

    expect(await screen.findByRole("heading", { name: "Week 3" })).toBeTruthy()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(String(fetchMock.mock.calls[0][0])).toContain(
      "/workspaces/1/documents/9/original"
    )
  })

  it("shows the raw text under Source, with nothing to edit", async () => {
    serving(TEXT)
    const user = userEvent.setup()
    preview()
    await screen.findByRole("heading", { name: "Week 3" })

    await user.click(screen.getByRole("button", { name: "Source" }))

    expect(screen.queryByRole("heading")).toBeNull()
    expect(screen.getByText(/# Week 3/)).toBeTruthy()
    expect(screen.queryByRole("textbox")).toBeNull()
  })

  it("offers the file instead of rendering one over the cap", async () => {
    serving("a".repeat(MAX_MARKDOWN_PREVIEW_BYTES + 1))
    const onOpen = vi.fn()
    const user = userEvent.setup()
    preview(onOpen)

    expect(
      await screen.findByText("This file is too large to preview")
    ).toBeTruthy()
    const [, inBody] = screen.getAllByRole("button", { name: "Open file" })
    await user.click(inBody)
    expect(onOpen).toHaveBeenCalled()
  })
})
