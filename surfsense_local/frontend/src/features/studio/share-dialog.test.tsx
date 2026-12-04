import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { cleanup, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"

import { render } from "@/test-utils"

import {
  createArtifactShare,
  readArtifactShare,
  revokeArtifactShare,
  type ArtifactShare,
} from "./api"
import { ShareButton } from "./share-dialog"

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
  vi.clearAllMocks()
})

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
    expect(
      screen.getByText(/points to this computer/)
    ).toBeTruthy()

    await user.click(screen.getByRole("button", { name: "Copy link" }))
    expect(writeText).toHaveBeenCalledWith(
      "http://localhost:3000/notebook/unguessable-token"
    )
    expect(
      await screen.findByRole("button", { name: "Copied" })
    ).toBeTruthy()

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
    expect(
      screen.queryByRole("button", { name: "Create link" })
    ).toBeNull()

    await user.click(screen.getByRole("button", { name: "Replace link" }))

    await waitFor(() =>
      expect(createArtifactShare).toHaveBeenCalledWith(12)
    )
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
})
