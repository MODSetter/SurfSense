import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"

import { render } from "@/test-utils"

import { SearchServerSetting } from "./search-server-setting"

/** The API's search routes, keeping what each was sent. */
function serving(answer?: (url: string | null) => Response) {
  let url: string | null = null
  let webrouter = false
  const sent: unknown[] = []
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const path = String(input)
      expect([
        "/web-search/server",
        "/web-search/webrouter",
        "/web-search/off",
      ]).toContain(path)
      if (path === "/web-search/off") {
        expect(init?.method).toBe("POST")
        sent.push("off")
        url = null
        webrouter = false
      } else if (init?.method === "PUT") {
        const body = JSON.parse(String(init.body)) as {
          url?: string | null
          on?: boolean
        }
        sent.push(body)
        if (path === "/web-search/webrouter") webrouter = Boolean(body.on)
        else {
          const refused = answer?.(body.url ?? null)
          if (refused) return refused
          url = body.url ?? null
        }
      }
      return Response.json({ url, webrouter })
    })
  )
  return sent
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe("the search server setting", () => {
  it("says search is off until a server is named, and offers none of its own", async () => {
    serving()
    render(<SearchServerSetting />)

    const field = await screen.findByRole("textbox", { name: "Web search" })

    expect(
      await screen.findByText(/Search is off until you choose one/)
    ).toBeTruthy()
    expect((field as HTMLInputElement).value).toBe("")
    expect(field.getAttribute("placeholder")).toBeNull()
    expect(screen.queryByRole("button", { name: "Turn search off" })).toBeNull()
    expect(document.body.textContent).not.toContain("surfsense.com")
  })

  it("saves a firm's own server, and turns search off on request", async () => {
    const sent = serving()
    const user = userEvent.setup()
    render(<SearchServerSetting />)

    await user.type(
      await screen.findByRole("textbox", { name: "Web search" }),
      "https://search.firm.example"
    )
    await user.click(screen.getByRole("button", { name: "Save" }))
    await user.click(
      await screen.findByRole("button", { name: "Turn search off" })
    )

    await waitFor(() =>
      expect(sent).toEqual([{ url: "https://search.firm.example" }, "off"])
    )
    expect(
      (screen.getByRole("textbox", { name: "Web search" }) as HTMLInputElement)
        .value
    ).toBe("")
  })

  it("says what an address the server refused must look like", async () => {
    serving(() =>
      Response.json(
        { detail: [{ msg: "must be an http or https address" }] },
        { status: 422 }
      )
    )
    const user = userEvent.setup()
    render(<SearchServerSetting />)

    await user.type(
      await screen.findByRole("textbox", { name: "Web search" }),
      "search.firm.example"
    )
    await user.click(screen.getByRole("button", { name: "Save" }))

    expect(
      await screen.findByText(
        "Enter the server’s address, starting with https:// or http://."
      )
    ).toBeTruthy()
  })

  it("says the save failed, not what an address must look like, when the app errs", async () => {
    serving(() => new Response("Internal Server Error", { status: 500 }))
    const user = userEvent.setup()
    render(<SearchServerSetting />)

    await user.type(
      await screen.findByRole("textbox", { name: "Web search" }),
      "https://search.firm.example"
    )
    await user.click(screen.getByRole("button", { name: "Save" }))

    expect(
      await screen.findByText("Couldn’t save the search server. Try again.")
    ).toBeTruthy()
    expect(
      screen.queryByText(
        "Enter the server’s address, starting with https:// or http://."
      )
    ).toBeNull()
  })

  it("offers WebRouter, off until the user turns it on", async () => {
    const sent = serving()
    const user = userEvent.setup()
    render(<SearchServerSetting />)

    const toggle = await screen.findByRole("switch", {
      name: "Search through WebRouter",
    })
    expect(toggle.getAttribute("aria-checked")).toBe("false")

    await user.click(toggle)

    await waitFor(() => expect(sent).toEqual([{ on: true }]))
    await waitFor(() =>
      expect(
        screen
          .getByRole("switch", { name: "Search through WebRouter" })
          .getAttribute("aria-checked")
      ).toBe("true")
    )
    expect(
      screen.getByText(/A server you name is always used instead/)
    ).toBeTruthy()
  })

  it("turns WebRouter off too, so Turn search off stops every search", async () => {
    const sent = serving()
    const user = userEvent.setup()
    render(<SearchServerSetting />)

    await user.click(
      await screen.findByRole("switch", { name: "Search through WebRouter" })
    )
    await user.click(
      await screen.findByRole("button", { name: "Turn search off" })
    )

    await waitFor(() => expect(sent).toEqual([{ on: true }, "off"]))
    await waitFor(() =>
      expect(
        screen
          .getByRole("switch", { name: "Search through WebRouter" })
          .getAttribute("aria-checked")
      ).toBe("false")
    )
    expect(screen.queryByRole("button", { name: "Turn search off" })).toBeNull()
  })

  it("waits for the WebRouter switch to save before turning search off", async () => {
    let release = () => {}
    const held = new Promise<void>((resolve) => {
      release = resolve
    })
    const sent: unknown[] = []
    let state = { url: null as string | null, webrouter: false }
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const path = String(input)
        if (path === "/web-search/webrouter" && init?.method === "PUT") {
          sent.push("on")
          await held
          state = { ...state, webrouter: true }
        } else if (path === "/web-search/off") {
          sent.push("off")
          state = { url: null, webrouter: false }
        }
        return Response.json(state)
      })
    )
    const user = userEvent.setup()
    render(<SearchServerSetting />)

    await user.type(
      await screen.findByRole("textbox", { name: "Web search" }),
      "https://search.firm.example"
    )
    state = { url: "https://search.firm.example", webrouter: false }
    await user.click(screen.getByRole("button", { name: "Save" }))
    await user.click(
      await screen.findByRole("switch", { name: "Search through WebRouter" })
    )
    await user.click(screen.getByRole("button", { name: "Turn search off" }))

    expect(sent).toEqual(["on"])
    release()

    await waitFor(() => expect(sent).toEqual(["on", "off"]))
    await waitFor(() =>
      expect(
        screen
          .getByRole("switch", { name: "Search through WebRouter" })
          .getAttribute("aria-checked")
      ).toBe("false")
    )
  })
})
