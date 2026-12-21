import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { toast } from "sonner"

import { TooltipProvider } from "@/components/ui/tooltip"

import { dropOn, fakeDataTransfer } from "../fake-data-transfer"
import { SourcesPanel } from "../sources-panel"
import { useSources } from "../use-sources"

vi.mock("sonner", () => ({
  toast: { error: vi.fn(), info: vi.fn(), success: vi.fn() },
}))

const LIST =
  "/workspaces/1/documents?document_type=FILE&document_type=NOTE&limit=200&offset=0"

function source(id: number, title: string, folderId: number) {
  return {
    id,
    title,
    document_type: "FILE" as const,
    mime_type: null,
    status: "ready" as const,
    error_message: null,
    created_at: "2026-10-04T00:00:00Z",
    updated_at: "2026-10-04T00:00:00Z",
    folder_id: folderId,
  }
}

// The Library (1) holds Research (2), which holds 2024 (3).
const FOLDERS = [
  { id: 1, parent_id: null, name: "Library" },
  { id: 2, parent_id: 1, name: "Research" },
  { id: 3, parent_id: 2, name: "2024" },
]
const DOCUMENTS = [
  source(10, "notes.md", 1),
  source(20, "paper.pdf", 2),
  source(30, "deep.txt", 3),
]

type Call = { path: string; method: string; body: unknown }

type Route = (body: FormData | null) => Promise<Response>

/**
 * The folders API as the backend serves it, recording every write. `upload`
 * and `health` replace those routes' answers.
 */
function folderApi({
  upload,
  health,
}: { upload?: Route; health?: Route } = {}) {
  let folders = [...FOLDERS]
  let documents = [...DOCUMENTS]
  const writes: Call[] = []
  const fetchMock = vi.fn(
    async (input: RequestInfo | URL, init?: RequestInit) => {
      // The Docker build calls the API under /api.
      const path = String(input).replace(/^\/api/, "")
      const method = init?.method ?? "GET"
      const body =
        init?.body instanceof FormData
          ? init.body
          : init?.body
            ? JSON.parse(String(init.body))
            : null
      if (method !== "GET") writes.push({ path, method, body })
      if (path.endsWith("/events")) return new Promise<Response>(() => {})
      if (path === LIST) return Response.json(documents)
      if (path === "/workspaces/1/folders" && method === "GET") {
        return Response.json(folders)
      }
      if (path === "/workspaces/1/folders" && method === "POST") {
        const created = { id: 4, ...(body as { name: string }) }
        folders = [...folders, created as (typeof folders)[number]]
        return Response.json(created, { status: 201 })
      }
      const folderMatch = path.match(/^\/workspaces\/1\/folders\/(\d+)$/)
      if (folderMatch && method === "PATCH") {
        const id = Number(folderMatch[1])
        folders = folders.map((folder) =>
          folder.id === id ? { ...folder, ...(body as object) } : folder
        )
        return Response.json(folders.find((folder) => folder.id === id))
      }
      const summaryMatch = path.match(
        /^\/workspaces\/1\/folders\/(\d+)\/summary$/
      )
      if (summaryMatch) {
        // Research holds paper.pdf and deep.txt, and one filed Studio output
        // the panel never lists.
        return Response.json({ folders: 1, sources: 2, artifacts: 1 })
      }
      if (folderMatch && method === "DELETE") {
        return new Response(null, { status: 204 })
      }
      if (path === "/workspaces/1/documents/move") {
        const { document_ids, folder_id } = body as {
          document_ids: number[]
          folder_id: number
        }
        documents = documents.map((document) =>
          document_ids.includes(document.id)
            ? { ...document, folder_id }
            : document
        )
        return Response.json({ moved: document_ids, skipped: [] })
      }
      if (path === "/workspaces/1/documents/upload") {
        if (upload) return upload(body as FormData)
        return Response.json(
          { created: [], duplicates: [], rejected: [] },
          { status: 201 }
        )
      }
      if (path === "/health" && health) return health(null)
      return Response.json({ detail: "not found" }, { status: 404 })
    }
  )
  vi.stubGlobal("fetch", fetchMock)
  return { writes }
}

function TreeHarness({ realOpen = false }: { realOpen?: boolean }) {
  const sources = useSources(1)
  return (
    <TooltipProvider>
      <SourcesPanel
        documents={sources.documents}
        index={sources.index}
        selectedDocumentIds={sources.includedDocumentIds}
        folderTicks={sources.folderTicks}
        highlightedDocumentId={null}
        isLoading={sources.isLoading}
        isDeleting={sources.isDeleting}
        error={sources.error}
        upload={{
          isUploading: sources.isUploading,
          onUpload: (files) => void sources.upload(files),
          onUploadFolder: (entries) => void sources.uploadEntries(entries),
        }}
        onOpen={realOpen ? sources.openOriginal : vi.fn()}
        onReveal={vi.fn()}
        onRetry={vi.fn()}
        onCancel={vi.fn()}
        onDelete={vi.fn()}
        onDeleteSelected={vi.fn()}
        onSelectionChange={sources.setDocumentIncluded}
        onFolderSelectionChange={sources.setFolderIncluded}
        onToggleAll={sources.toggleAllIncluded}
        onDropFiles={(entries, folderId) =>
          void sources.uploadEntries(entries, folderId)
        }
        folderActions={sources.folderActions}
      />
      <output aria-label="Source scope">
        {JSON.stringify(sources.sourceScope)}
      </output>
    </TooltipProvider>
  )
}

const row = (name: string) => screen.getByRole("treeitem", { name })

// A row starts taking drops in an effect after it appears, and a drop that comes
// sooner lands on the panel. The drag library sets `draggable` in that same effect.
async function rowTakingDrops(name: string) {
  const found = await screen.findByRole("treeitem", { name })
  await waitFor(() => expect(found.getAttribute("draggable")).toBe("true"))
  return found
}

// jsdom lays nothing out: give a name the widths of one its row cuts off.
function cutOff(element: HTMLElement) {
  Object.defineProperty(element, "scrollWidth", {
    configurable: true,
    value: 320,
  })
  Object.defineProperty(element, "clientWidth", {
    configurable: true,
    value: 120,
  })
}
const scopeSent = () =>
  JSON.parse(screen.getByLabelText("Source scope").textContent ?? "null")

/** A folder dropped from the desktop, as Chromium's entry API gives its entry. */
function droppedFolder(name: string, files: Record<string, File>) {
  const fileEntry = (path: string, file: File) => ({
    isFile: true,
    isDirectory: false,
    fullPath: `/${name}/${path}`,
    file: (resolve: (file: File) => void) => resolve(file),
  })
  const directory = {
    isFile: false,
    isDirectory: true,
    fullPath: `/${name}`,
    createReader: () => {
      let read = false
      return {
        readEntries: (resolve: (entries: unknown[]) => void) => {
          const page = read
            ? []
            : Object.entries(files).map(([path, file]) => fileEntry(path, file))
          read = true
          resolve(page)
        },
      }
    },
  }
  return directory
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
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  localStorage.clear()
})

describe("source tree", () => {
  it("lists folders before sources and walks them with the arrow keys", async () => {
    folderApi()
    const user = userEvent.setup()
    render(<TreeHarness />)

    const research = await screen.findByRole("treeitem", { name: "Research" })
    expect(screen.getByRole("tree", { name: "Sources" })).toBeTruthy()
    expect(
      screen
        .getAllByRole("treeitem")
        .map((item) => item.getAttribute("aria-label"))
    ).toEqual(["Research", "notes.md"])
    expect(research.getAttribute("aria-expanded")).toBe("false")
    expect(research.getAttribute("aria-level")).toBe("1")

    research.focus()
    await user.keyboard("{ArrowRight}")
    expect(research.getAttribute("aria-expanded")).toBe("true")
    expect(row("paper.pdf").getAttribute("aria-level")).toBe("2")

    await user.keyboard("{ArrowDown}")
    expect(document.activeElement).toBe(row("2024"))
    await user.keyboard("{ArrowLeft}")
    expect(document.activeElement).toBe(research)
    await user.keyboard("{ArrowLeft}")
    expect(research.getAttribute("aria-expanded")).toBe("false")
    expect(screen.queryByRole("treeitem", { name: "paper.pdf" })).toBeNull()
  })

  it("ticks everything in a folder with Space and sends the folder, not its rows", async () => {
    folderApi()
    const user = userEvent.setup()
    render(<TreeHarness />)

    await screen.findByRole("treeitem", { name: "Research" })
    row("Research").focus()
    await user.keyboard(" ")

    const folderBox = screen.getByRole("checkbox", {
      name: "Select folder Research",
    })
    expect(folderBox.getAttribute("aria-checked")).toBe("true")
    expect(scopeSent()).toEqual({
      all: false,
      folder_ids: [2],
      excluded_folder_ids: [],
      document_ids: [],
      excluded_document_ids: [],
    })

    await user.keyboard("{ArrowRight}")
    await user.click(screen.getByRole("checkbox", { name: "Select paper.pdf" }))
    expect(folderBox.getAttribute("aria-checked")).toBe("mixed")
    expect(scopeSent()).toMatchObject({
      folder_ids: [2],
      excluded_document_ids: [20],
    })
  })

  it("announces each row's tick on the row a keyboard user is on", async () => {
    folderApi()
    const user = userEvent.setup()
    render(<TreeHarness />)

    const research = await screen.findByRole("treeitem", { name: "Research" })
    expect(research.getAttribute("aria-checked")).toBe("false")
    research.focus()
    await user.keyboard("{ArrowRight}")
    await user.click(screen.getByRole("checkbox", { name: "Select paper.pdf" }))

    expect(row("paper.pdf").getAttribute("aria-checked")).toBe("true")
    expect(research.getAttribute("aria-checked")).toBe("mixed")
  })

  it("makes a folder at the top of the Library", async () => {
    const { writes } = folderApi()
    const user = userEvent.setup()
    render(<TreeHarness />)

    await screen.findByRole("treeitem", { name: "Research" })
    await user.click(screen.getByRole("button", { name: "Add sources" }))
    await user.click(
      await screen.findByRole("menuitem", { name: "New folder" })
    )
    const dialog = await screen.findByRole("dialog", { name: "New folder" })
    await user.type(within(dialog).getByLabelText("Name"), "Archive")
    await user.click(within(dialog).getByRole("button", { name: "Create" }))

    expect(
      await screen.findByRole("treeitem", { name: "Archive" })
    ).toBeTruthy()
    expect(writes).toContainEqual({
      path: "/workspaces/1/folders",
      method: "POST",
      body: { parent_id: 1, name: "Archive" },
    })
  })

  it("renames a folder from its menu", async () => {
    const { writes } = folderApi()
    const user = userEvent.setup()
    render(<TreeHarness />)

    await user.click(
      await screen.findByRole("button", { name: "Actions for folder Research" })
    )
    await user.click(await screen.findByRole("menuitem", { name: "Rename" }))
    const dialog = await screen.findByRole("dialog", { name: "Rename folder" })
    const name = within(dialog).getByLabelText("Name")
    await user.clear(name)
    await user.type(name, "Papers")
    await user.click(within(dialog).getByRole("button", { name: "Rename" }))

    expect(await screen.findByRole("treeitem", { name: "Papers" })).toBeTruthy()
    expect(writes).toContainEqual({
      path: "/workspaces/1/folders/2",
      method: "PATCH",
      body: { name: "Papers" },
    })
  })

  it("moves a source with the Move to… picker", async () => {
    const { writes } = folderApi()
    const user = userEvent.setup()
    render(<TreeHarness />)

    await user.click(
      await screen.findByRole("button", { name: "Actions for notes.md" })
    )
    await user.click(await screen.findByRole("menuitem", { name: "Move to…" }))
    const dialog = await screen.findByRole("dialog", { name: "Move notes.md" })
    await user.click(within(dialog).getByRole("radio", { name: "Research" }))
    await user.click(within(dialog).getByRole("button", { name: "Move" }))

    await waitFor(() =>
      expect(writes).toContainEqual({
        path: "/workspaces/1/documents/move",
        method: "POST",
        body: { document_ids: [10], folder_id: 2 },
      })
    )
    // The folder it went to opens, showing it there.
    expect(
      (await screen.findByRole("treeitem", { name: "notes.md" })).getAttribute(
        "aria-level"
      )
    ).toBe("2")
  })

  it("moves Ctrl-clicked sources from different folders together with Move to…", async () => {
    const { writes } = folderApi()
    const user = userEvent.setup()
    render(<TreeHarness />)
    const research = await screen.findByRole("treeitem", { name: "Research" })
    research.focus()
    await user.keyboard("{ArrowRight}")

    // One by its name, which on its own would open the file.
    await user.keyboard("{Control>}")
    await user.click(
      within(row("paper.pdf")).getByRole("button", { name: "paper.pdf" })
    )
    await user.click(row("notes.md"))
    await user.keyboard("{/Control}")
    expect(screen.getByRole("tree").getAttribute("aria-multiselectable")).toBe(
      "true"
    )
    expect(row("paper.pdf").getAttribute("aria-selected")).toBe("true")
    expect(row("notes.md").getAttribute("aria-selected")).toBe("true")
    expect(research.getAttribute("aria-selected")).toBe("false")
    // The selection is not the chat scope: nothing was ticked or unticked.
    expect(scopeSent()).toEqual(
      expect.objectContaining({ document_ids: [], excluded_document_ids: [] })
    )

    await user.click(
      screen.getByRole("button", { name: "Actions for notes.md" })
    )
    await user.click(await screen.findByRole("menuitem", { name: "Move to…" }))
    const dialog = await screen.findByRole("dialog", { name: "Move 2 items" })
    await user.click(within(dialog).getByRole("radio", { name: "2024" }))
    await user.click(within(dialog).getByRole("button", { name: "Move" }))

    await waitFor(() =>
      expect(writes).toContainEqual({
        path: "/workspaces/1/documents/move",
        method: "POST",
        body: { document_ids: [20, 10], folder_id: 3 },
      })
    )
    await waitFor(() =>
      expect(
        screen
          .getAllByRole("treeitem")
          .filter((item) => item.getAttribute("aria-selected") === "true")
      ).toEqual([])
    )
  })

  it("drags a Shift-click range onto a folder, moving a selected folder's contents with it", async () => {
    const { writes } = folderApi()
    const user = userEvent.setup()
    render(<TreeHarness />)
    const research = await screen.findByRole("treeitem", { name: "Research" })
    await user.click(screen.getByRole("button", { name: "Add sources" }))
    await user.click(
      await screen.findByRole("menuitem", { name: "New folder" })
    )
    const dialog = await screen.findByRole("dialog", { name: "New folder" })
    await user.type(within(dialog).getByLabelText("Name"), "Archive")
    await user.click(within(dialog).getByRole("button", { name: "Create" }))
    const archive = await rowTakingDrops("Archive")
    research.focus()
    await user.keyboard("{ArrowRight}")

    await user.click(research)
    await user.keyboard("{Shift>}")
    await user.click(row("notes.md"))
    await user.keyboard("{/Shift}")
    expect(
      screen
        .getAllByRole("treeitem")
        .filter((item) => item.getAttribute("aria-selected") === "true")
        .map((item) => item.getAttribute("aria-label"))
    ).toEqual(["Research", "2024", "paper.pdf", "notes.md"])

    const dataTransfer = fakeDataTransfer()
    fireEvent.dragStart(row("notes.md"), { dataTransfer })
    dropOn(archive, dataTransfer)

    await waitFor(() =>
      expect(writes).toContainEqual({
        path: "/workspaces/1/documents/move",
        method: "POST",
        body: { document_ids: [10], folder_id: 4 },
      })
    )
    expect(writes).toContainEqual({
      path: "/workspaces/1/folders/2",
      method: "PATCH",
      body: { parent_id: 4 },
    })
    // 2024 and paper.pdf ride along inside Research.
    expect(writes.map((write) => write.path)).not.toContain(
      "/workspaces/1/folders/3"
    )
  })

  it("selects with Shift and the arrow keys or Ctrl+A, and Escape clears it", async () => {
    folderApi()
    const user = userEvent.setup()
    render(<TreeHarness />)
    const research = await screen.findByRole("treeitem", { name: "Research" })
    const selected = () =>
      screen
        .getAllByRole("treeitem")
        .filter((item) => item.getAttribute("aria-selected") === "true")
        .map((item) => item.getAttribute("aria-label"))

    research.focus()
    await user.keyboard("{Shift>}{ArrowDown}{/Shift}")
    expect(document.activeElement).toBe(row("notes.md"))
    expect(selected()).toEqual(["Research", "notes.md"])

    await user.keyboard("{Escape}")
    expect(selected()).toEqual([])

    await user.keyboard("{Control>}a{/Control}")
    expect(selected()).toEqual(["Research", "notes.md"])
  })

  it("keeps a folder from moving inside itself", async () => {
    folderApi()
    const user = userEvent.setup()
    render(<TreeHarness />)

    await user.click(
      await screen.findByRole("button", { name: "Actions for folder Research" })
    )
    await user.click(await screen.findByRole("menuitem", { name: "Move to…" }))
    const dialog = await screen.findByRole("dialog", { name: "Move Research" })

    expect(
      within(dialog)
        .getAllByRole("radio")
        .map((radio) => radio.closest("label")?.textContent)
    ).toEqual(["Library"])
  })

  it("moves a folder dragged onto another folder", async () => {
    const { writes } = folderApi()
    const user = userEvent.setup()
    render(<TreeHarness />)
    const research = await screen.findByRole("treeitem", { name: "Research" })
    // A second top-level folder to drag Research into.
    await user.click(screen.getByRole("button", { name: "Add sources" }))
    await user.click(
      await screen.findByRole("menuitem", { name: "New folder" })
    )
    const dialog = await screen.findByRole("dialog", { name: "New folder" })
    await user.type(within(dialog).getByLabelText("Name"), "Archive")
    await user.click(within(dialog).getByRole("button", { name: "Create" }))
    const archive = await rowTakingDrops("Archive")

    const dataTransfer = fakeDataTransfer()
    fireEvent.dragStart(research, { dataTransfer })
    dropOn(archive, dataTransfer)

    await waitFor(() =>
      expect(writes).toContainEqual({
        path: "/workspaces/1/folders/2",
        method: "PATCH",
        body: { parent_id: 4 },
      })
    )
  })

  it("names how many sources and filed outputs a folder delete removes", async () => {
    const { writes } = folderApi()
    const user = userEvent.setup()
    render(<TreeHarness />)

    await user.click(
      await screen.findByRole("button", { name: "Actions for folder Research" })
    )
    await user.click(await screen.findByRole("menuitem", { name: "Delete" }))
    const dialog = await screen.findByRole("alertdialog", {
      name: "Delete Research?",
    })
    expect(dialog.textContent).toContain("the 2 sources in it")
    expect(dialog.textContent).toContain("the 1 Studio output filed in it")
    await user.click(
      within(dialog).getByRole("button", {
        name: "Delete folder and 2 sources",
      })
    )

    await waitFor(() =>
      expect(writes).toContainEqual({
        path: "/workspaces/1/folders/2",
        method: "DELETE",
        body: null,
      })
    )
  })

  it("filters by name and opens the folders holding a match", async () => {
    folderApi()
    const user = userEvent.setup()
    render(<TreeHarness />)

    await screen.findByRole("treeitem", { name: "Research" })
    await user.click(screen.getByRole("button", { name: "Filter sources" }))
    await user.type(
      screen.getByRole("searchbox", { name: "Filter sources by name" }),
      "DEEP"
    )

    expect(
      screen
        .getAllByRole("treeitem")
        .map((item) => item.getAttribute("aria-label"))
    ).toEqual(["Research", "2024", "deep.txt"])
    expect(row("2024").getAttribute("aria-expanded")).toBe("true")

    await user.clear(
      screen.getByRole("searchbox", { name: "Filter sources by name" })
    )
    await user.type(
      screen.getByRole("searchbox", { name: "Filter sources by name" }),
      "nothing like it"
    )
    expect(screen.getByText("No sources match “nothing like it”")).toBeTruthy()
  })

  it("keeps the filter out of sight until asked, and Escape clears it", async () => {
    folderApi()
    const user = userEvent.setup()
    render(<TreeHarness />)

    await screen.findByRole("treeitem", { name: "Research" })
    expect(screen.queryByRole("searchbox")).toBeNull()

    await user.click(screen.getByRole("button", { name: "Filter sources" }))
    const field = screen.getByRole("searchbox", {
      name: "Filter sources by name",
    })
    expect(document.activeElement).toBe(field)
    await user.type(field, "DEEP")
    await user.keyboard("{Escape}")

    expect(screen.queryByRole("searchbox")).toBeNull()
    expect(document.activeElement).toBe(
      screen.getByRole("button", { name: "Filter sources" })
    )
    expect(screen.getByRole("treeitem", { name: "notes.md" })).toBeTruthy()
  })

  it("uploads a folder dropped on a folder row into it, with each file's path", async () => {
    const { writes } = folderApi()
    render(<TreeHarness />)
    const research = await rowTakingDrops("Research")
    const a = new File(["a"], "a.md", { type: "text/markdown" })
    const b = new File(["b"], "b.txt", { type: "text/plain" })
    const clutter = new File(["x"], "HEAD")

    dropOn(
      research,
      fakeDataTransfer({
        entries: [
          droppedFolder("Trip", {
            "a.md": a,
            "sub/b.txt": b,
            ".git/HEAD": clutter,
          }),
        ],
      })
    )

    await waitFor(() =>
      expect(
        writes.some((write) => write.path === "/workspaces/1/documents/upload")
      ).toBe(true)
    )
    const sent = writes.find(
      (write) => write.path === "/workspaces/1/documents/upload"
    )?.body as FormData
    expect(sent.getAll("files")).toEqual([a, b])
    expect(sent.get("folder_id")).toBe("2")
    expect(JSON.parse(String(sent.get("relative_paths")))).toEqual([
      "Trip/a.md",
      "Trip/sub/b.txt",
    ])
  })

  it("uploads a picked folder with each file's path", async () => {
    const { writes } = folderApi()
    const user = userEvent.setup()
    render(<TreeHarness />)
    await screen.findByRole("treeitem", { name: "Research" })
    const a = new File(["a"], "a.md", { type: "text/markdown" })
    Object.defineProperty(a, "webkitRelativePath", { value: "Trip/a.md" })

    const picker = screen.getByLabelText("Upload a source folder")
    expect(picker.hasAttribute("webkitdirectory")).toBe(true)
    await user.upload(picker, a)

    await waitFor(() =>
      expect(
        writes.some((write) => write.path === "/workspaces/1/documents/upload")
      ).toBe(true)
    )
    const sent = writes.find(
      (write) => write.path === "/workspaces/1/documents/upload"
    )?.body as FormData
    expect(sent.get("folder_id")).toBeNull()
    expect(JSON.parse(String(sent.get("relative_paths")))).toEqual([
      "Trip/a.md",
    ])
  })

  it("uploads files picked from a folder's menu into that folder", async () => {
    const { writes } = folderApi()
    const user = userEvent.setup()
    render(<TreeHarness />)
    const a = new File(["a"], "a.md", { type: "text/markdown" })

    await user.click(
      await screen.findByRole("button", { name: "Actions for folder Research" })
    )
    await user.click(
      await screen.findByRole("menuitem", { name: "Upload files here…" })
    )
    await user.upload(screen.getByLabelText("Upload files into Research"), a)

    await waitFor(() =>
      expect(
        writes.some((write) => write.path === "/workspaces/1/documents/upload")
      ).toBe(true)
    )
    const sent = writes.find(
      (write) => write.path === "/workspaces/1/documents/upload"
    )?.body as FormData
    expect(sent.getAll("files")).toEqual([a])
    expect(sent.get("folder_id")).toBe("2")
    expect(sent.get("relative_paths")).toBeNull()
  })

  it("uploads a folder picked from a folder's menu under that folder, with each file's path", async () => {
    const { writes } = folderApi()
    const user = userEvent.setup()
    render(<TreeHarness />)
    const a = new File(["a"], "a.md", { type: "text/markdown" })
    Object.defineProperty(a, "webkitRelativePath", { value: "Trip/a.md" })

    await user.click(
      await screen.findByRole("button", { name: "Actions for folder Research" })
    )
    await user.click(
      await screen.findByRole("menuitem", { name: "Upload folder here…" })
    )
    const picker = screen.getByLabelText("Upload a folder into Research")
    expect(picker.hasAttribute("webkitdirectory")).toBe(true)
    await user.upload(picker, a)

    await waitFor(() =>
      expect(
        writes.some((write) => write.path === "/workspaces/1/documents/upload")
      ).toBe(true)
    )
    const sent = writes.find(
      (write) => write.path === "/workspaces/1/documents/upload"
    )?.body as FormData
    expect(sent.get("folder_id")).toBe("2")
    expect(JSON.parse(String(sent.get("relative_paths")))).toEqual([
      "Trip/a.md",
    ])
  })

  it("skips the lock file Office keeps beside a document it has open", async () => {
    const { writes } = folderApi()
    render(<TreeHarness />)
    const research = await rowTakingDrops("Research")
    const plan = new File(["plan"], "plan.docx")
    const lock = new File(["owner"], "~$plan.docx")

    dropOn(
      research,
      fakeDataTransfer({
        entries: [
          droppedFolder("Trip", { "plan.docx": plan, "~$plan.docx": lock }),
        ],
      })
    )

    await waitFor(() =>
      expect(
        writes.some((write) => write.path === "/workspaces/1/documents/upload")
      ).toBe(true)
    )
    const sent = writes.find(
      (write) => write.path === "/workspaces/1/documents/upload"
    )?.body as FormData
    expect(sent.getAll("files")).toEqual([plan])
  })

  it("adds a folder's other files when one of them cannot be read", async () => {
    let id = 100
    const { writes } = folderApi({
      // Chromium fails a whole request when it cannot read one of its files.
      upload: async (body) => {
        const files = body?.getAll("files") as File[]
        if (files.some((file) => file.name === "budget.xlsx")) {
          throw new TypeError("Failed to fetch")
        }
        return Response.json(
          {
            created: files.map((file) => source(id++, file.name, 2)),
            duplicates: [],
            rejected: [],
          },
          { status: 201 }
        )
      },
    })
    render(<TreeHarness />)
    const research = await rowTakingDrops("Research")
    const a = new File(["a"], "a.md", { type: "text/markdown" })
    const budget = new File(["b"], "budget.xlsx")
    const b = new File(["c"], "b.txt", { type: "text/plain" })

    dropOn(
      research,
      fakeDataTransfer({
        entries: [
          droppedFolder("Trip", {
            "a.md": a,
            "budget.xlsx": budget,
            "sub/b.txt": b,
          }),
        ],
      })
    )

    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith(
        "2 sources added",
        expect.objectContaining({
          description:
            "Ingestion is running in the background. Rejected: budget.xlsx " +
            "(Couldn’t be read; it may be open in another app)",
        })
      )
    )
    const sent = writes
      .filter((write) => write.path === "/workspaces/1/documents/upload")
      .map((write) => write.body as FormData)
    expect(sent.map((body) => body.getAll("files"))).toEqual([
      [a, budget, b],
      [a],
      [budget],
      [b],
    ])
    expect(JSON.parse(String(sent[3].get("relative_paths")))).toEqual([
      "Trip/sub/b.txt",
    ])
    expect(sent[3].get("folder_id")).toBe("2")
  })

  it("still reports a failed upload when the app's server does not answer", async () => {
    const unanswered = async () => {
      throw new TypeError("Failed to fetch")
    }
    folderApi({ upload: unanswered, health: unanswered })
    render(<TreeHarness />)
    const research = await rowTakingDrops("Research")

    dropOn(
      research,
      fakeDataTransfer({
        entries: [
          droppedFolder("Trip", {
            "a.md": new File(["a"], "a.md", { type: "text/markdown" }),
            "b.txt": new File(["b"], "b.txt", { type: "text/plain" }),
          }),
        ],
      })
    )

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Couldn’t add your sources",
        expect.objectContaining({ description: "Failed to fetch" })
      )
    )
    expect(toast.success).not.toHaveBeenCalled()
  })

  it("keeps what the retry added when the server refuses one file of it", async () => {
    let id = 100
    folderApi({
      upload: async (body) => {
        const files = body?.getAll("files") as File[]
        if (files.some((file) => file.name === "budget.xlsx")) {
          throw new TypeError("Failed to fetch")
        }
        if (files[0].name === "b.txt") {
          return Response.json(
            { detail: "No space left on device" },
            { status: 500 }
          )
        }
        return Response.json(
          {
            created: files.map((file) => source(id++, file.name, 2)),
            duplicates: [],
            rejected: [],
          },
          { status: 201 }
        )
      },
    })
    render(<TreeHarness />)
    const research = await rowTakingDrops("Research")

    dropOn(
      research,
      fakeDataTransfer({
        entries: [
          droppedFolder("Trip", {
            "a.md": new File(["a"], "a.md", { type: "text/markdown" }),
            "budget.xlsx": new File(["b"], "budget.xlsx"),
            "b.txt": new File(["c"], "b.txt", { type: "text/plain" }),
          }),
        ],
      })
    )

    await waitFor(() =>
      expect(toast.success).toHaveBeenCalledWith(
        "1 source added",
        expect.objectContaining({
          description:
            "Ingestion is running in the background. Rejected: " +
            "b.txt (No space left on device), " +
            "budget.xlsx (Couldn’t be read; it may be open in another app)",
        })
      )
    )
    expect(toast.error).not.toHaveBeenCalled()
  })

  it("does not blame the files when the server stops answering partway", async () => {
    let id = 100
    const unanswered = async () => {
      throw new TypeError("Failed to fetch")
    }
    folderApi({
      upload: async (body) => {
        const files = body?.getAll("files") as File[]
        if (files.length > 1 || files[0].name !== "a.md") return unanswered()
        return Response.json(
          {
            created: [source(id++, "a.md", 2)],
            duplicates: [],
            rejected: [],
          },
          { status: 201 }
        )
      },
      health: unanswered,
    })
    render(<TreeHarness />)
    const research = await rowTakingDrops("Research")

    dropOn(
      research,
      fakeDataTransfer({
        entries: [
          droppedFolder("Trip", {
            "a.md": new File(["a"], "a.md", { type: "text/markdown" }),
            "b.txt": new File(["b"], "b.txt", { type: "text/plain" }),
          }),
        ],
      })
    )

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith(
        "Couldn’t add your sources",
        expect.objectContaining({ description: "Failed to fetch" })
      )
    )
    expect(toast.success).not.toHaveBeenCalled()
  })

  it("sets aside a file over 500 MB and uploads the rest", async () => {
    const { writes } = folderApi()
    const user = userEvent.setup()
    render(<TreeHarness />)
    await screen.findByRole("treeitem", { name: "Research" })
    const small = new File(["a"], "small.md", { type: "text/markdown" })
    const huge = new File(["b"], "huge.pdf", { type: "application/pdf" })
    Object.defineProperty(huge, "size", { value: 501 * 1024 * 1024 })

    await user.upload(screen.getByLabelText("Upload source files"), [
      small,
      huge,
    ])

    await waitFor(() =>
      expect(toast.info).toHaveBeenCalledWith(
        "No new sources added",
        expect.objectContaining({
          description: "Rejected: huge.pdf (Over 500 MB)",
        })
      )
    )
    const sent = writes.find(
      (write) => write.path === "/workspaces/1/documents/upload"
    )?.body as FormData
    expect(sent.getAll("files")).toEqual([small])
  })

  it("shows a cut-off name in full on hover and on keyboard focus, and the row still ticks", async () => {
    folderApi()
    const user = userEvent.setup()
    render(<TreeHarness />)
    const research = await screen.findByRole("treeitem", { name: "Research" })

    const source = within(row("notes.md")).getByRole("button", {
      name: "notes.md",
    })
    cutOff(source)
    await user.hover(source)
    expect((await screen.findByRole("tooltip")).textContent).toBe("notes.md")
    await user.unhover(source)
    await waitFor(() => expect(screen.queryByRole("tooltip")).toBeNull())

    // jsdom never matches :focus-visible; a keyboard user's focus would.
    const matches = Element.prototype.matches
    vi.spyOn(Element.prototype, "matches").mockImplementation(function (
      this: Element,
      selector: string
    ) {
      return selector === ":focus-visible"
        ? this === document.activeElement
        : matches.call(this, selector)
    })
    cutOff(within(research).getByRole("button", { name: "Research" }))
    act(() => research.focus())
    expect((await screen.findByRole("tooltip")).textContent).toBe("Research")
    // Nothing starts ticked: Space and a click tick.
    await user.keyboard(" ")
    expect(research.getAttribute("aria-checked")).toBe("true")
    await user.click(screen.getByRole("checkbox", { name: "Select notes.md" }))
    expect(row("notes.md").getAttribute("aria-checked")).toBe("true")
  })
})

describe("sources in the Docker image", { tags: ["docker"] }, () => {
  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it("offers Download instead of Open, and no Show in folder: the file is in the container", async () => {
    folderApi()
    const user = userEvent.setup()
    render(<TreeHarness />)

    await user.click(
      await screen.findByRole("button", { name: "Actions for notes.md" })
    )

    expect(
      await screen.findByRole("menuitem", { name: "Download" })
    ).toBeTruthy()
    expect(screen.queryByRole("menuitem", { name: "Open" })).toBeNull()
    expect(
      screen.queryByRole("menuitem", { name: "Show in folder" })
    ).toBeNull()
  })

  it("downloads the original the browser can keep, from the API", async () => {
    folderApi()
    const clicked: { href: string; download: string }[] = []
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement
    ) {
      clicked.push({
        href: this.getAttribute("href") ?? "",
        download: this.download,
      })
    })
    const user = userEvent.setup()
    render(<TreeHarness realOpen />)

    await user.click(
      await screen.findByRole("button", { name: "Actions for notes.md" })
    )
    await user.click(await screen.findByRole("menuitem", { name: "Download" }))

    expect(clicked).toEqual([
      { href: "/api/workspaces/1/documents/10/original", download: "" },
    ])
    expect(toast.error).not.toHaveBeenCalled()
  })

  it("does nothing on a click or Enter on a source with no preview: downloading is a menu choice", async () => {
    folderApi()
    const download = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => {})
    const user = userEvent.setup()
    render(<TreeHarness realOpen />)
    await screen.findByRole("treeitem", { name: "Research" })

    await user.click(
      within(row("notes.md")).getByRole("button", { name: "notes.md" })
    )
    row("notes.md").focus()
    await user.keyboard("{Enter}")

    expect(download).not.toHaveBeenCalled()
    expect(toast.error).not.toHaveBeenCalled()
  })
})
