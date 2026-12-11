import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import {
  act,
  cleanup,
  fireEvent,
  screen,
  waitFor,
} from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { toast } from "sonner"

import { TooltipProvider } from "@/components/ui/tooltip"
import { render } from "@/test-utils"

import { dropOn, fakeDataTransfer } from "./fake-data-transfer"
import { SourcesPanel } from "./sources-panel"
import { useSources } from "./use-sources"

vi.mock("sonner", () => ({
  toast: {
    error: vi.fn(),
    info: vi.fn(),
    success: vi.fn(),
  },
}))

const pendingDocument = {
  id: 7,
  title: "guide.txt",
  document_type: "FILE" as const,
  mime_type: null,
  status: "pending" as const,
  error_message: null,
  created_at: "2026-09-05T00:00:00Z",
  updated_at: "2026-09-05T00:00:00Z",
}

const pendingPdf = {
  ...pendingDocument,
  id: 9,
  title: "report.pdf",
  mime_type: "application/pdf",
}

function SourceHarness() {
  const sources = useSources(1)
  return (
    <TooltipProvider>
      <SourcesPanel
        documents={sources.documents}
        selectedDocumentIds={sources.includedDocumentIds}
        highlightedDocumentId={null}
        isLoading={sources.isLoading}
        isDeleting={sources.isDeleting}
        error={sources.error}
        upload={{
          isUploading: sources.isUploading,
          onUpload: (files) => void sources.upload(files),
        }}
        onOpen={(id) => void sources.openOriginal(id)}
        onReveal={(id) => void sources.revealOriginal(id)}
        onRetry={(id) => void sources.retry(id)}
        onCancel={(id) => void sources.cancel(id)}
        onDelete={(id) => void sources.deleteOne(id)}
        onDeleteSelected={() => void sources.deleteSelected()}
        onSelectionChange={sources.setDocumentIncluded}
        onToggleAll={sources.toggleAllIncluded}
        onDropFiles={(entries, folderId) =>
          void sources.uploadEntries(entries, folderId)
        }
      />
    </TooltipProvider>
  )
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      unobserve() {}
      disconnect() {}
    }
  )
  Object.defineProperty(HTMLElement.prototype, "scrollIntoView", {
    configurable: true,
    value: vi.fn(),
  })
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  localStorage.clear()
})

describe("source upload", () => {
  it("previews a PDF source before ingestion finishes", async () => {
    const user = userEvent.setup()
    const onPreview = vi.fn()
    render(
      <TooltipProvider>
        <SourcesPanel
          documents={[pendingPdf]}
          selectedDocumentIds={[]}
          highlightedDocumentId={null}
          isLoading={false}
          isDeleting={false}
          error={null}
          onOpen={vi.fn()}
          onPreview={onPreview}
          onReveal={vi.fn()}
          onRetry={vi.fn()}
          onCancel={vi.fn()}
          onDelete={vi.fn()}
          onDeleteSelected={vi.fn()}
          onSelectionChange={vi.fn()}
          onToggleAll={vi.fn()}
        />
      </TooltipProvider>
    )

    await user.click(screen.getByRole("button", { name: "report.pdf" }))
    expect(onPreview).toHaveBeenCalledWith(9)

    await user.click(
      screen.getByRole("button", { name: "Actions for report.pdf" })
    )
    await user.click(await screen.findByRole("menuitem", { name: "Preview" }))
    expect(onPreview).toHaveBeenCalledTimes(2)
  })

  it("uses selection, processing, and retry controls in the icon slot", () => {
    const ready = {
      ...pendingDocument,
      id: 1,
      title:
        "A very long ready source name that must stay inside the panel.pdf",
      status: "ready" as const,
    }
    const processing = {
      ...pendingDocument,
      id: 2,
      title: "processing.pdf",
      status: "processing" as const,
    }
    const failed = {
      ...pendingDocument,
      id: 3,
      title: "failed.pdf",
      status: "failed" as const,
    }

    render(
      <TooltipProvider>
        <SourcesPanel
          documents={[ready, processing, failed]}
          selectedDocumentIds={[]}
          highlightedDocumentId={ready.id}
          isLoading={false}
          isDeleting={false}
          error={null}
          onOpen={vi.fn()}
          onReveal={vi.fn()}
          onRetry={vi.fn()}
          onCancel={vi.fn()}
          onDelete={vi.fn()}
          onDeleteSelected={vi.fn()}
          onSelectionChange={vi.fn()}
          onToggleAll={vi.fn()}
        />
      </TooltipProvider>
    )

    const readyCheckbox = screen.getByLabelText(`Select ${ready.title}`)
    expect(readyCheckbox).toBeTruthy()
    expect(screen.queryByLabelText("Select processing.pdf")).toBeNull()
    expect(screen.queryByLabelText("Select failed.pdf")).toBeNull()
    expect(
      screen.getByRole("status", { name: "Processing processing.pdf" })
    ).toBeTruthy()
    const retryButton = screen.getByRole("button", {
      name: "Ingestion failed. Retry failed.pdf",
    })
    expect(retryButton).toBeTruthy()
    const retryIcons = retryButton.querySelectorAll("svg")
    expect(retryIcons[0]?.getAttribute("class")).toContain("text-destructive")
    expect(retryIcons[0]?.getAttribute("class")).toContain(
      "group-hover/source:opacity-0"
    )
    expect(retryIcons[1]?.getAttribute("class")).toContain(
      "text-muted-foreground"
    )
    expect(retryIcons[1]?.getAttribute("class")).toContain(
      "group-hover/source:opacity-100"
    )
    expect(
      screen.getAllByRole("button", { name: /^Actions for / })
    ).toHaveLength(3)
    expect(HTMLElement.prototype.scrollIntoView).toHaveBeenCalledWith({
      behavior: "smooth",
      block: "nearest",
    })
    const readyButton = screen.getByRole("button", { name: ready.title })
    const actionsButton = screen.getByRole("button", {
      name: `Actions for ${ready.title}`,
    })
    expect(readyButton.className).not.toContain("truncate")
    expect(readyButton.className).toContain("sidebar-row-title-fade")
    // The row's first line; a recording adds a second below it.
    expect(readyButton.parentElement?.className).toContain("h-7.5")
    expect(readyButton.parentElement?.className).toContain("gap-1.5")
    const readyRow = screen.getByRole("treeitem", { name: ready.title })
    expect(readyRow.className).toContain("overflow-hidden")
    expect(readyRow.className).toContain("pl-1")
    expect(readyRow.className).toContain("rounded-lg")
    expect(readyRow.className).toContain("hover:bg-muted")
    expect(readyRow.className).toContain("dark:hover:bg-muted/50")
    expect(readyRow.className).toContain("border-ring")
    expect(readyRow.className).not.toContain("bg-sidebar-accent")
    expect(readyRow.className).not.toContain("text-white")
    expect(readyRow.getAttribute("aria-current")).toBe("true")
    expect(readyCheckbox.getAttribute("aria-checked")).toBe("false")
    expect(screen.getByRole("button", { name: "Select all" })).toBeTruthy()
    expect(screen.queryByRole("button", { name: /Delete \(/ })).toBeNull()
    expect(actionsButton.className).toContain("size-6")
    expect(actionsButton.className).toContain("group-hover/source:opacity-100")
    expect(actionsButton.className).not.toContain(
      "group-focus-within/source:opacity-100"
    )
    expect(actionsButton.className).toContain("focus-visible:opacity-100")
  })

  it("shows a generic retry hint on plain hover of just the icon", async () => {
    const failed = {
      ...pendingDocument,
      title: "failed.pdf",
      status: "failed" as const,
      error_message: "connection refused",
    }
    const user = userEvent.setup()

    render(
      <TooltipProvider>
        <SourcesPanel
          documents={[failed]}
          selectedDocumentIds={[]}
          highlightedDocumentId={null}
          isLoading={false}
          isDeleting={false}
          error={null}
          onOpen={vi.fn()}
          onReveal={vi.fn()}
          onRetry={vi.fn()}
          onCancel={vi.fn()}
          onDelete={vi.fn()}
          onDeleteSelected={vi.fn()}
          onSelectionChange={vi.fn()}
          onToggleAll={vi.fn()}
        />
      </TooltipProvider>
    )

    const retryIcon = screen.getByLabelText(
      "Ingestion failed. Retry failed.pdf"
    )
    await user.hover(retryIcon)
    const generic = await screen.findByText("Ingestion failed. Retry again.")
    expect(generic.getAttribute("data-side")).toBe("top")
  })

  it("reveals the real error above the whole row while Ctrl/Cmd is held", async () => {
    const failed = {
      ...pendingDocument,
      title: "failed.pdf",
      status: "failed" as const,
      error_message: "connection refused",
    }
    const user = userEvent.setup()

    render(
      <TooltipProvider>
        <SourcesPanel
          documents={[failed]}
          selectedDocumentIds={[]}
          highlightedDocumentId={null}
          isLoading={false}
          isDeleting={false}
          error={null}
          onOpen={vi.fn()}
          onReveal={vi.fn()}
          onRetry={vi.fn()}
          onCancel={vi.fn()}
          onDelete={vi.fn()}
          onDeleteSelected={vi.fn()}
          onSelectionChange={vi.fn()}
          onToggleAll={vi.fn()}
        />
      </TooltipProvider>
    )

    // Hovering the title, not the icon, proves this covers the whole row.
    const title = screen.getByRole("button", { name: "failed.pdf" })
    await user.hover(title)
    expect(screen.queryByText("connection refused")).toBeNull()

    window.dispatchEvent(
      new KeyboardEvent("keydown", { key: "Control", ctrlKey: true })
    )
    const real = await screen.findByText("connection refused")
    expect(real.getAttribute("data-side")).toBe("top")

    window.dispatchEvent(
      new KeyboardEvent("keyup", { key: "Control", ctrlKey: false })
    )
    await waitFor(() =>
      expect(screen.queryByText("connection refused")).toBeNull()
    )
  })

  it("reveals the real error when Ctrl/Cmd was held before the row was hovered", async () => {
    const failed = {
      ...pendingDocument,
      title: "failed.pdf",
      status: "failed" as const,
      error_message: "connection refused",
    }
    const user = userEvent.setup()

    render(
      <TooltipProvider>
        <SourcesPanel
          documents={[failed]}
          selectedDocumentIds={[]}
          highlightedDocumentId={null}
          isLoading={false}
          isDeleting={false}
          error={null}
          onOpen={vi.fn()}
          onReveal={vi.fn()}
          onRetry={vi.fn()}
          onCancel={vi.fn()}
          onDelete={vi.fn()}
          onDeleteSelected={vi.fn()}
          onSelectionChange={vi.fn()}
          onToggleAll={vi.fn()}
        />
      </TooltipProvider>
    )

    await user.keyboard("{Control>}")
    await user.hover(screen.getByRole("button", { name: "failed.pdf" }))
    const real = await screen.findByText("connection refused")
    expect(real.getAttribute("data-side")).toBe("top")

    await user.keyboard("{/Control}")
    await waitFor(() =>
      expect(screen.queryByText("connection refused")).toBeNull()
    )
  })

  describe("keeps the real error closed once Ctrl/Cmd is up", () => {
    const failed = {
      ...pendingDocument,
      title: "failed.pdf",
      status: "failed" as const,
      error_message: "connection refused",
    }
    const processing = {
      ...failed,
      status: "processing" as const,
      error_message: null,
    }
    const panel = (document: typeof failed | typeof processing) => (
      <TooltipProvider>
        <SourcesPanel
          documents={[document]}
          selectedDocumentIds={[]}
          highlightedDocumentId={null}
          isLoading={false}
          isDeleting={false}
          error={null}
          onOpen={vi.fn()}
          onReveal={vi.fn()}
          onRetry={vi.fn()}
          onCancel={vi.fn()}
          onDelete={vi.fn()}
          onDeleteSelected={vi.fn()}
          onSelectionChange={vi.fn()}
          onToggleAll={vi.fn()}
        />
      </TooltipProvider>
    )

    it("after a press on the row before it failed", async () => {
      const user = userEvent.setup()
      const { rerender } = render(panel(processing))

      await user.keyboard("{Control>}")
      await user.hover(screen.getByRole("button", { name: "failed.pdf" }))
      await user.keyboard("{/Control}")
      rerender(panel(failed))
      expect(screen.queryByText("connection refused")).toBeNull()

      // The row still answers a fresh press.
      await user.keyboard("{Control>}")
      expect(await screen.findByText("connection refused")).toBeTruthy()
      await user.keyboard("{/Control}")
    })

    it("after a retry that failed again", async () => {
      const user = userEvent.setup()
      const { rerender } = render(panel(failed))

      await user.keyboard("{Control>}")
      await user.hover(screen.getByRole("button", { name: "failed.pdf" }))
      await screen.findByText("connection refused")
      rerender(panel(processing))
      // The tooltip itself, not its text: while it fades out it is still in the
      // document, and takes the error back as its text when the row fails again.
      await waitFor(() => expect(screen.queryByRole("tooltip")).toBeNull())
      await user.keyboard("{/Control}")
      rerender(panel(failed))
      expect(screen.queryByText("connection refused")).toBeNull()

      await user.keyboard("{Control>}")
      expect(await screen.findByText("connection refused")).toBeTruthy()
      await user.keyboard("{/Control}")
    })
  })

  it("listens for Ctrl/Cmd only while a failed row is hovered", async () => {
    const ready = {
      ...pendingDocument,
      id: 1,
      title: "ready.pdf",
      status: "ready" as const,
    }
    const failed = {
      ...pendingDocument,
      id: 2,
      title: "failed.pdf",
      status: "failed" as const,
      error_message: "connection refused",
    }
    const added = vi.spyOn(window, "addEventListener")
    const removed = vi.spyOn(window, "removeEventListener")
    const keydownListeners = () =>
      added.mock.calls.filter(([type]) => type === "keydown").length -
      removed.mock.calls.filter(([type]) => type === "keydown").length
    const user = userEvent.setup()

    render(
      <TooltipProvider>
        <SourcesPanel
          documents={[ready, failed]}
          selectedDocumentIds={[]}
          highlightedDocumentId={null}
          isLoading={false}
          isDeleting={false}
          error={null}
          onOpen={vi.fn()}
          onReveal={vi.fn()}
          onRetry={vi.fn()}
          onCancel={vi.fn()}
          onDelete={vi.fn()}
          onDeleteSelected={vi.fn()}
          onSelectionChange={vi.fn()}
          onToggleAll={vi.fn()}
        />
      </TooltipProvider>
    )
    const before = keydownListeners()

    await user.hover(screen.getByRole("button", { name: "ready.pdf" }))
    expect(keydownListeners()).toBe(before)
    await user.hover(screen.getByRole("button", { name: "failed.pdf" }))
    expect(keydownListeners()).toBe(before + 1)
    await user.unhover(screen.getByRole("button", { name: "failed.pdf" }))
    expect(keydownListeners()).toBe(before)

    added.mockRestore()
    removed.mockRestore()
  })

  it("offers per-source delete but disables it while processing", async () => {
    const onDelete = vi.fn()
    const user = userEvent.setup()

    render(
      <TooltipProvider>
        <SourcesPanel
          documents={[
            pendingDocument,
            {
              ...pendingDocument,
              id: 2,
              title: "processing.pdf",
              status: "processing",
            },
          ]}
          selectedDocumentIds={[]}
          highlightedDocumentId={null}
          isLoading={false}
          isDeleting={false}
          error={null}
          onOpen={vi.fn()}
          onReveal={vi.fn()}
          onRetry={vi.fn()}
          onCancel={vi.fn()}
          onDelete={onDelete}
          onDeleteSelected={vi.fn()}
          onSelectionChange={vi.fn()}
          onToggleAll={vi.fn()}
        />
      </TooltipProvider>
    )

    await user.click(
      screen.getByRole("button", { name: "Actions for processing.pdf" })
    )
    expect(
      (await screen.findByRole("menuitem", { name: "Delete" })).getAttribute(
        "data-disabled"
      )
    ).not.toBeNull()
    await user.keyboard("{Escape}")

    await user.click(
      screen.getByRole("button", { name: "Actions for guide.txt" })
    )
    expect(
      (await screen.findByRole("menuitem", { name: "Delete" })).getAttribute(
        "data-disabled"
      )
    ).toBeNull()
    await user.click(await screen.findByRole("menuitem", { name: "Delete" }))
    await user.click(screen.getByRole("button", { name: "Delete source" }))

    expect(onDelete).toHaveBeenCalledWith(pendingDocument.id)
  })

  it("cancels a processing source from the overflow menu", async () => {
    const onCancel = vi.fn()
    const user = userEvent.setup()

    render(
      <TooltipProvider>
        <SourcesPanel
          documents={[
            {
              ...pendingDocument,
              title: "processing.pdf",
              status: "processing",
            },
          ]}
          selectedDocumentIds={[]}
          highlightedDocumentId={null}
          isLoading={false}
          isDeleting={false}
          error={null}
          onOpen={vi.fn()}
          onReveal={vi.fn()}
          onRetry={vi.fn()}
          onCancel={onCancel}
          onDelete={vi.fn()}
          onDeleteSelected={vi.fn()}
          onSelectionChange={vi.fn()}
          onToggleAll={vi.fn()}
        />
      </TooltipProvider>
    )

    await user.click(
      screen.getByRole("button", { name: "Actions for processing.pdf" })
    )
    await user.click(await screen.findByRole("menuitem", { name: "Cancel" }))
    expect(onCancel).toHaveBeenCalledWith(pendingDocument.id)
  })

  it("permanently deletes one failed source after confirmation", async () => {
    const failedDocument = {
      ...pendingDocument,
      title: "broken.pdf",
      status: "failed" as const,
    }
    const fetchMock = vi.fn(
      async (_input: RequestInfo | URL, init?: RequestInit) =>
        init?.method === "DELETE"
          ? new Response(null, { status: 204 })
          : Response.json([failedDocument])
    )
    vi.stubGlobal("fetch", fetchMock)
    const user = userEvent.setup()

    render(<SourceHarness />)
    await user.click(
      await screen.findByRole("button", { name: "Actions for broken.pdf" })
    )
    await user.click(await screen.findByRole("menuitem", { name: "Delete" }))
    expect(
      screen.getByRole("alertdialog", { name: "Delete 1 source?" })
    ).toBeTruthy()
    await user.click(screen.getByRole("button", { name: "Delete source" }))

    await waitFor(() => expect(screen.queryByText("broken.pdf")).toBeNull())
    expect(fetchMock).toHaveBeenCalledWith(
      "/workspaces/1/documents/7",
      expect.objectContaining({ method: "DELETE" })
    )
  })

  it("uploads multipart files, reports duplicates, and shows the source ready when the workspace reports it", async () => {
    let uploaded = false
    let events!: ReadableStreamDefaultController<Uint8Array>
    const stream = new Response(
      new ReadableStream<Uint8Array>({
        start(controller) {
          events = controller
        },
      }),
      { headers: { "Content-Type": "text/event-stream" } }
    )
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const path = String(input)
        if (path === "/workspaces/1/events") {
          return stream
        }
        if (
          path ===
            "/workspaces/1/documents?document_type=FILE&document_type=NOTE&limit=200&offset=0" &&
          !uploaded
        ) {
          return Response.json([])
        }
        if (
          path === "/workspaces/1/documents/upload" &&
          init?.method === "POST"
        ) {
          uploaded = true
          return Response.json(
            {
              created: [pendingDocument],
              duplicates: [{ filename: "copy.txt", document_id: 7 }],
              rejected: [
                {
                  filename: "broken.pdf",
                  reason: "file contents do not match .pdf",
                },
              ],
            },
            { status: 201 }
          )
        }
        if (
          path ===
          "/workspaces/1/documents?document_type=FILE&document_type=NOTE&limit=200&offset=0"
        ) {
          return Response.json([{ ...pendingDocument, status: "ready" }])
        }
        return Response.json({ detail: "not found" }, { status: 404 })
      }
    )
    vi.stubGlobal("fetch", fetchMock)
    const user = userEvent.setup()

    render(<SourceHarness />)
    await screen.findByText("No sources yet")

    const file = new File(["local research"], "guide.txt", {
      type: "text/plain",
    })
    const input = screen.getByLabelText("Upload source files")
    expect(input.getAttribute("accept")).toContain(".pdf")
    expect(input.getAttribute("accept")).toContain(".webp")
    await user.upload(input, file)

    expect(await screen.findByText("guide.txt")).toBeTruthy()
    expect(
      await screen.findByRole("status", { name: "Processing guide.txt" })
    ).toBeTruthy()
    events.enqueue(
      new TextEncoder().encode(
        `: connected\n\nevent: documents\ndata: ${JSON.stringify({
          ids: [pendingDocument.id],
          status: "ready",
        })}\n\n`
      )
    )
    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith("1 source added", {
        id: "source-upload-outcome",
        description:
          "Ingestion is running in the background. Already present: copy.txt " +
          "Rejected: broken.pdf (file contents do not match .pdf)",
      })
    )

    const uploadCall = fetchMock.mock.calls.find(
      ([path, init]) =>
        path === "/workspaces/1/documents/upload" && init?.method === "POST"
    )
    const body = uploadCall?.[1]?.body
    expect(body).toBeInstanceOf(FormData)
    expect((body as FormData).get("files")).toBe(file)
    expect(new Headers(uploadCall?.[1]?.headers).has("Content-Type")).toBe(
      false
    )

    // Only a ready source has a tick box; a new one starts unticked.
    await waitFor(
      () =>
        expect(
          screen.getByLabelText("Select guide.txt").getAttribute("aria-checked")
        ).toBe("false"),
      { timeout: 3000 }
    )
  })

  it("puts a new upload at the top before the list is refetched", async () => {
    const existing = {
      ...pendingDocument,
      id: 3,
      title: "old.txt",
      status: "ready" as const,
    }
    const second = { ...pendingDocument, id: 8, title: "second.txt" }
    let listed = 0
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        const path = String(input)
        if (
          path === "/workspaces/1/documents/upload" &&
          init?.method === "POST"
        ) {
          return Response.json(
            {
              created: [pendingDocument, second],
              duplicates: [],
              rejected: [],
            },
            { status: 201 }
          )
        }
        if (
          path ===
          "/workspaces/1/documents?document_type=FILE&document_type=NOTE&limit=200&offset=0"
        ) {
          listed += 1
          // Only the first load answers; a refetch never lands, so what shows
          // after the upload is the panel's own update alone.
          return listed === 1
            ? Response.json([existing])
            : new Promise<Response>(() => {})
        }
        return Response.json({ detail: "not found" }, { status: 404 })
      }
    )
    vi.stubGlobal("fetch", fetchMock)
    const user = userEvent.setup()

    render(<SourceHarness />)
    await screen.findByText("old.txt")
    await user.upload(screen.getByLabelText("Upload source files"), [
      new File(["a"], "guide.txt", { type: "text/plain" }),
      new File(["b"], "second.txt", { type: "text/plain" }),
    ])

    await screen.findByText("second.txt")
    const titles = screen
      .getAllByRole("treeitem")
      .map((row) => row.textContent ?? "")
    // Newest first, as the server lists them: the batch's later id leads.
    expect(titles.findIndex((t) => t.includes("second.txt"))).toBe(0)
    expect(titles.findIndex((t) => t.includes("guide.txt"))).toBe(1)
    expect(titles.findIndex((t) => t.includes("old.txt"))).toBe(2)
  })

  it("rejects unsupported selections before uploading", async () => {
    const fetchMock = vi.fn(
      async (_input: RequestInfo | URL, init?: RequestInit) => {
        if (init?.method === "POST") {
          return Response.json(
            { detail: "Unsupported file type" },
            { status: 400 }
          )
        }
        return Response.json([])
      }
    )
    vi.stubGlobal("fetch", fetchMock)
    const user = userEvent.setup({ applyAccept: false })

    render(<SourceHarness />)
    await screen.findByText("No sources yet")
    await user.upload(
      screen.getByLabelText("Upload source files"),
      new File(["content"], "unsupported.exe")
    )

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Couldn’t add your source",
        expect.objectContaining({
          id: "source-upload-error",
          description: "Unsupported file type: unsupported.exe",
        })
      )
    )
    expect(fetchMock).not.toHaveBeenCalledWith(
      "/workspaces/1/documents/upload",
      expect.anything()
    )
    expect(screen.queryByText("Source action failed")).toBeNull()
  })

  it("says a cloud shortcut holds no document, and sends nothing", async () => {
    const fetchMock = vi.fn(async () => Response.json([]))
    vi.stubGlobal("fetch", fetchMock)
    const user = userEvent.setup({ applyAccept: false })

    render(<SourceHarness />)
    await screen.findByText("No sources yet")
    await user.upload(
      screen.getByLabelText("Upload source files"),
      new File(
        ['{"url": "https://paper.dropbox.com/doc"}'],
        "overview.md.paper"
      )
    )

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Couldn’t add your source",
        expect.objectContaining({
          id: "source-upload-error",
          description:
            "Online-only shortcut with no document inside: overview.md.paper. " +
            "Export the document from Dropbox or Google Drive as a file " +
            "SurfSense reads, such as PDF, Word, Excel or Markdown, and add that.",
        })
      )
    )
    expect(fetchMock).not.toHaveBeenCalledWith(
      "/workspaces/1/documents/upload",
      expect.anything()
    )
  })

  it("names five cloud shortcuts and puts the rest in an ellipsis", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Response.json([]))
    )
    const user = userEvent.setup({ applyAccept: false })

    render(<SourceHarness />)
    await screen.findByText("No sources yet")
    await user.upload(screen.getByLabelText("Upload source files"), [
      ...Array.from(
        { length: 7 },
        (_, index) => new File(["{}"], `doc ${index + 1}.paper`)
      ),
      new File(["x"], "tool.exe"),
    ])

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Couldn’t add your sources",
        expect.objectContaining({
          description:
            "Online-only shortcuts with no documents inside: doc 1.paper, " +
            "doc 2.paper, doc 3.paper, doc 4.paper, doc 5.paper, …. Export " +
            "the documents from Dropbox or Google Drive as files SurfSense " +
            "reads, such as PDF, Word, Excel or Markdown, and add those. " +
            "Unsupported file type: tool.exe",
        })
      )
    )
  })

  it("still explains a shortcut when the upload beside it fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) =>
        init?.method === "POST"
          ? Response.json({ detail: "The disk is full" }, { status: 507 })
          : Response.json([])
      )
    )
    const user = userEvent.setup({ applyAccept: false })

    render(<SourceHarness />)
    await screen.findByText("No sources yet")
    await user.upload(screen.getByLabelText("Upload source files"), [
      new File(["a"], "a.md", { type: "text/markdown" }),
      new File(["{}"], "b.paper"),
    ])

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Couldn’t add your sources",
        expect.objectContaining({
          id: "source-upload-error",
          description: expect.stringMatching(
            /^Online-only shortcut with no document inside: b\.paper\. .+ and add that\. \S/
          ),
        })
      )
    )
  })

  it("includes no source by default and can select them", async () => {
    const documents = [
      {
        ...pendingDocument,
        id: 7,
        title: "first.txt",
        status: "ready" as const,
      },
      {
        ...pendingDocument,
        id: 8,
        title: "second.txt",
        status: "ready" as const,
      },
    ]
    vi.stubGlobal(
      "fetch",
      vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
        if (init?.method === "DELETE") {
          return new Response(null, { status: 204 })
        }
        return Response.json(documents)
      })
    )
    const user = userEvent.setup()

    render(<SourceHarness />)
    const firstCheckbox = await screen.findByLabelText("Select first.txt")
    const secondCheckbox = screen.getByLabelText("Select second.txt")
    expect(firstCheckbox.getAttribute("aria-checked")).toBe("false")
    expect(secondCheckbox.getAttribute("aria-checked")).toBe("false")

    await user.click(screen.getByRole("button", { name: "Select all" }))
    expect(firstCheckbox.getAttribute("aria-checked")).toBe("true")
    expect(secondCheckbox.getAttribute("aria-checked")).toBe("true")
    expect(screen.getByRole("button", { name: "Clear" })).toBeTruthy()

    await user.click(firstCheckbox)
    expect(firstCheckbox.getAttribute("aria-checked")).toBe("false")
    expect(secondCheckbox.getAttribute("aria-checked")).toBe("true")
  })

  it("adds files dropped on the panel as sources", async () => {
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        if (
          String(input) === "/workspaces/1/documents/upload" &&
          init?.method === "POST"
        ) {
          return Response.json(
            { created: [pendingDocument], duplicates: [], rejected: [] },
            { status: 201 }
          )
        }
        return Response.json([])
      }
    )
    vi.stubGlobal("fetch", fetchMock)
    render(<SourceHarness />)
    await screen.findByText("No sources yet")
    const panel = screen.getByRole("region", { name: "Sources" })
    const file = new File(["local research"], "guide.txt", {
      type: "text/plain",
    })

    const dataTransfer = fakeDataTransfer({ files: [file] })
    fireEvent.dragEnter(panel, { dataTransfer })
    fireEvent.dragOver(panel, { dataTransfer })
    expect(
      await screen.findByText("Drop files to add them as sources")
    ).toBeTruthy()
    fireEvent.drop(panel, { dataTransfer })

    await waitFor(() => {
      const upload = fetchMock.mock.calls.find(
        ([path, init]) =>
          path === "/workspaces/1/documents/upload" && init?.method === "POST"
      )
      expect((upload?.[1]?.body as FormData).get("files")).toBe(file)
    })
    expect(screen.queryByText("Drop files to add them as sources")).toBeNull()
  })

  it("ignores a drag that carries no files", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Response.json([]))
    )
    render(<SourceHarness />)
    await screen.findByText("No sources yet")

    const panel = screen.getByRole("region", { name: "Sources" })
    const dataTransfer = fakeDataTransfer({ types: ["text/plain"] })
    fireEvent.dragEnter(panel, { dataTransfer })
    fireEvent.dragOver(panel, { dataTransfer })
    // A frame, when the panel would light up for files.
    await act(() => new Promise(requestAnimationFrame))

    expect(screen.queryByText("Drop files to add them as sources")).toBeNull()
    // Out of the window, which ends the drag.
    fireEvent.dragLeave(panel, { dataTransfer })
  })

  it("takes recordings in the formats speech recognition reads", async () => {
    const fetchMock = vi.fn(
      async (input: RequestInfo | URL, init?: RequestInit) => {
        if (
          String(input) === "/workspaces/1/documents/upload" &&
          init?.method === "POST"
        ) {
          return Response.json(
            { created: [], duplicates: [], rejected: [] },
            { status: 201 }
          )
        }
        return Response.json([])
      }
    )
    vi.stubGlobal("fetch", fetchMock)
    render(<SourceHarness />)
    await screen.findByText("No sources yet")

    const accept = screen
      .getByLabelText("Upload source files")
      .getAttribute("accept")
      ?.split(",")
    expect(accept).toEqual(
      expect.arrayContaining([".wav", ".mp3", ".flac", ".ogg", ".oga"])
    )
    // Opus waits for the decoder that comes later.
    expect(accept).not.toContain(".opus")

    const recordings = ["talk.wav", "talk.MP3", "talk.flac", "talk.ogg"].map(
      (name) => new File(["audio"], name)
    )
    dropOn(
      screen.getByRole("region", { name: "Sources" }),
      fakeDataTransfer({
        files: [...recordings, new File(["audio"], "voice.opus")],
      })
    )

    await waitFor(() => {
      const upload = fetchMock.mock.calls.find(
        ([path, init]) =>
          path === "/workspaces/1/documents/upload" && init?.method === "POST"
      )
      expect((upload?.[1]?.body as FormData).getAll("files")).toEqual(
        recordings
      )
    })
  })

  it("refuses an unsupported dropped file before uploading", async () => {
    const fetchMock = vi.fn(async () => Response.json([]))
    vi.stubGlobal("fetch", fetchMock)
    render(<SourceHarness />)
    await screen.findByText("No sources yet")

    dropOn(
      screen.getByRole("region", { name: "Sources" }),
      fakeDataTransfer({ files: [new File(["content"], "unsupported.exe")] })
    )

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Couldn’t add your source",
        expect.objectContaining({
          description: "Unsupported file type: unsupported.exe",
        })
      )
    )
    expect(fetchMock).not.toHaveBeenCalledWith(
      "/workspaces/1/documents/upload",
      expect.anything()
    )
  })
})
