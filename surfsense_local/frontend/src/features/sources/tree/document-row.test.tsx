import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, render, screen, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"

import { TooltipProvider } from "@/components/ui/tooltip"

import type { WorkspaceDocument } from "../api"
import { DocumentRow } from "./document-row"
import type { DocumentRowActions } from "./source-tree"

const video = (status: WorkspaceDocument["status"]): WorkspaceDocument => ({
  id: 40,
  title: "clip.mp4",
  document_type: "FILE",
  mime_type: "video/mp4",
  status,
  error_message: null,
  created_at: "2026-10-04T00:00:00Z",
  updated_at: "2026-10-04T00:00:00Z",
  folder_id: null,
})

const actions = (): DocumentRowActions => ({
  onOpen: vi.fn(),
  onReveal: vi.fn(),
  onRetry: vi.fn(),
  onCancel: vi.fn(),
  onDelete: vi.fn(),
  onSelectionChange: vi.fn(),
})

function renderRow(
  document: WorkspaceDocument,
  rowActions: DocumentRowActions
) {
  render(
    <TooltipProvider>
      <ul>
        <DocumentRow
          rowKey={`document:${document.id}`}
          level={1}
          setSize={1}
          posInSet={1}
          tabbable
          document={document}
          parent={null}
          selected={false}
          highlighted={false}
          isDeleting={false}
          movable={false}
          takesFiles={false}
          events={{
            register: () => () => {},
            focused: vi.fn(),
            keyDown: vi.fn(),
          }}
          actions={rowActions}
        />
      </ul>
    </TooltipProvider>
  )
  return screen.getByRole("treeitem", { name: document.title })
}

afterEach(cleanup)

describe("a video row", () => {
  it("shows the video in place of a checkbox and opens on its title", async () => {
    const rowActions = actions()
    const user = userEvent.setup()
    const row = renderRow(video("ready"), rowActions)

    expect(within(row).queryByRole("checkbox")).toBeNull()
    expect(row.querySelector('svg[aria-hidden="true"]')).toBeTruthy()
    expect(row.getAttribute("aria-checked")).toBeNull()

    await user.click(within(row).getByRole("button", { name: "clip.mp4" }))

    expect(rowActions.onOpen).toHaveBeenCalledWith(40)
    expect(rowActions.onSelectionChange).not.toHaveBeenCalled()
  })

  it("offers Open but no Select or Deselect in its menu", async () => {
    const user = userEvent.setup()
    const row = renderRow(video("ready"), actions())

    await user.click(
      within(row).getByRole("button", { name: "Actions for clip.mp4" })
    )

    expect(await screen.findByRole("menuitem", { name: "Open" })).toBeTruthy()
    expect(screen.queryByRole("menuitem", { name: "Select" })).toBeNull()
    expect(screen.queryByRole("menuitem", { name: "Deselect" })).toBeNull()
  })

  it("keeps the spinner while a video is still being stored", () => {
    const row = renderRow(video("processing"), actions())

    expect(screen.getByLabelText("Processing clip.mp4")).toBeTruthy()
    expect(within(row).queryByRole("checkbox")).toBeNull()
  })
})
