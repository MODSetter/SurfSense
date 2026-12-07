import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { act, cleanup, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"

import { render } from "@/test-utils"

import {
  createArtifactShare,
  readArtifactShare,
  revokeArtifactShare,
  type ArtifactShare,
} from "./api"
import { ShareButton, ShareDialog } from "./share-dialog"

vi.mock("./api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("./api")>()
  return {
    ...actual,
    readArtifactShare: vi.fn(),
    createArtifactShare: vi.fn(),
    revokeArtifactShare: vi.fn(),
  }
})

const OFF: ArtifactShare = {
  shared: false,
  token: null,
  path: null,
  created_at: null,
  expires_at: null,
}

const SHARED: ArtifactShare = {
  shared: true,
  token: "unguessable-token",
  path: "/notebook/unguessable-token",
  created_at: "2026-12-04T12:00:00Z",
  expires_at: null,
}

beforeEach(() => {
  vi.mocked(readArtifactShare).mockResolvedValue(OFF)
  vi.mocked(createArtifactShare).mockResolvedValue(SHARED)
  vi.mocked(revokeArtifactShare).mockResolvedValue()
})

afterEach(() => {
  cleanup()
  vi.restoreAllMocks()
  vi.clearAllMocks()
})

function deferred<T>() {
  let resolve!: (value: T) => void
  const promise = new Promise<T>((done) => {
    resolve = done
  })
  return { promise, resolve }
}

async function openShare() {
  const user = userEvent.setup()
  render(<ShareButton artifactId={12} />)
  await user.click(screen.getByRole("button", { name: "Share" }))
  return user
}

describe("the share dialog", () => {
  it("creates a link, copies it, warns it is local, and stops sharing", async () => {
    const user = await openShare()
    const writeText = vi
      .spyOn(navigator.clipboard, "writeText")
      .mockResolvedValue()

    await user.click(await screen.findByRole("button", { name: "Create link" }))

    expect(createArtifactShare).toHaveBeenCalledWith(12)
    const field = await screen.findByRole("textbox", { name: "Public link" })
    expect((field as HTMLInputElement).value).toBe(
      "http://localhost:3000/notebook/unguessable-token"
    )
    expect(screen.getByText(/points to this computer/)).toBeTruthy()

    await user.click(screen.getByRole("button", { name: "Copy link" }))
    expect(writeText).toHaveBeenCalledWith(
      "http://localhost:3000/notebook/unguessable-token"
    )
    expect(await screen.findByRole("button", { name: "Copied" })).toBeTruthy()

    await user.click(screen.getByRole("button", { name: "Stop sharing" }))

    expect(revokeArtifactShare).toHaveBeenCalledWith(12)
    expect(
      await screen.findByRole("button", { name: "Create link" })
    ).toBeTruthy()
  })

  it("shows an existing link and can replace it", async () => {
    vi.mocked(readArtifactShare).mockResolvedValue(SHARED)
    const user = await openShare()

    expect(
      await screen.findByRole("textbox", { name: "Public link" })
    ).toBeTruthy()
    expect(screen.queryByRole("button", { name: "Create link" })).toBeNull()

    await user.click(screen.getByRole("button", { name: "Replace link" }))

    await waitFor(() => expect(createArtifactShare).toHaveBeenCalledWith(12))
  })

  it("says why a link could not be created", async () => {
    vi.mocked(createArtifactShare).mockRejectedValue(
      new Error("this artifact is not ready yet")
    )
    const user = await openShare()

    await user.click(await screen.findByRole("button", { name: "Create link" }))

    expect(
      await screen.findByText("this artifact is not ready yet")
    ).toBeTruthy()
  })

  it("offers Retry, not Create link, when the share read fails", async () => {
    vi.mocked(readArtifactShare).mockRejectedValueOnce(new Error("offline"))
    const user = await openShare()

    expect(await screen.findByRole("button", { name: "Retry" })).toBeTruthy()
    expect(screen.queryByRole("button", { name: "Create link" })).toBeNull()

    await user.click(screen.getByRole("button", { name: "Retry" }))

    expect(
      await screen.findByRole("button", { name: "Create link" })
    ).toBeTruthy()
  })

  it("says a link could not be copied and keeps it selectable", async () => {
    vi.mocked(readArtifactShare).mockResolvedValue(SHARED)
    vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(
      new Error("denied")
    )
    const user = await openShare()

    await user.click(await screen.findByRole("button", { name: "Copy link" }))

    expect(await screen.findByText(/Could not copy the link/)).toBeTruthy()
    expect(screen.getByRole("textbox", { name: "Public link" })).toBeTruthy()
  })

  it("drops the copied acknowledgement when the link is replaced", async () => {
    vi.mocked(readArtifactShare).mockResolvedValue(SHARED)
    vi.mocked(createArtifactShare).mockResolvedValue({
      ...SHARED,
      token: "second-token",
      path: "/notebook/second-token",
    })
    vi.spyOn(navigator.clipboard, "writeText").mockResolvedValue()
    const user = await openShare()

    await user.click(await screen.findByRole("button", { name: "Copy link" }))
    expect(await screen.findByRole("button", { name: "Copied" })).toBeTruthy()

    await user.click(screen.getByRole("button", { name: "Replace link" }))

    expect(
      await screen.findByRole("button", { name: "Copy link" })
    ).toBeTruthy()
    expect(screen.queryByRole("button", { name: "Copied" })).toBeNull()
  })

  it("writes a pending link to the artifact it was started for", async () => {
    const pending = deferred<ArtifactShare>()
    vi.mocked(createArtifactShare).mockReturnValue(pending.promise)
    const user = userEvent.setup()
    const view = render(
      <ShareDialog artifactId={12} open onOpenChange={() => {}} />
    )

    await user.click(await screen.findByRole("button", { name: "Create link" }))
    view.rerender(<ShareDialog artifactId={13} open onOpenChange={() => {}} />)
    expect(
      await screen.findByRole("button", { name: /Create link/ })
    ).toBeTruthy()

    await act(async () => {
      pending.resolve(SHARED)
      await pending.promise
    })

    expect(screen.getByRole("button", { name: /Create link/ })).toBeTruthy()
    expect(screen.queryByRole("textbox", { name: "Public link" })).toBeNull()
  })
})

describe("the share dialog in the Docker image", { tags: ["docker"] }, () => {
  it("copies the link under the API's /api base", async () => {
    vi.mocked(readArtifactShare).mockResolvedValue(SHARED)
    await openShare()

    const field = await screen.findByRole("textbox", { name: "Public link" })

    // Docker serves the app and the API from one origin, the API under /api.
    expect((field as HTMLInputElement).value).toBe(
      "http://localhost:3000/api/notebook/unguessable-token"
    )
  })
})
