import { useState } from "react"
import { describe, expect, it, vi, afterEach } from "vitest"
import { cleanup, screen } from "@testing-library/react"
import userEvent from "@testing-library/user-event"

import { render } from "@/test-utils"

import type { SignInHeader } from "../api"
import { HeaderRows } from "./header-rows"

afterEach(cleanup)

/** Rows under the test's own state, so adding and removing rerenders. */
function Rows({ initial }: { initial: SignInHeader[] }) {
  const [rows, setRows] = useState(initial)
  return <HeaderRows rows={rows} onChange={setRows} />
}

function valueInputs() {
  return screen.getAllByLabelText("Header value")
}

function showButtons() {
  return screen.getAllByRole("button", { name: "Show header value" })
}

function hideButtons() {
  return screen.getAllByRole("button", { name: "Hide header value" })
}

describe("HeaderRows value visibility", () => {
  it("hides each value by default", () => {
    render(
      <HeaderRows
        rows={[{ name: "Authorization", value: "Bearer abc" }]}
        onChange={vi.fn()}
      />
    )
    expect(valueInputs()[0]?.getAttribute("type")).toBe("password")
    expect(showButtons()).toHaveLength(1)
  })

  it("reveals a value on toggle, and hides it again", async () => {
    const user = userEvent.setup()
    render(
      <HeaderRows
        rows={[{ name: "Authorization", value: "Bearer abc" }]}
        onChange={vi.fn()}
      />
    )
    await user.click(showButtons()[0])
    expect(valueInputs()[0]?.getAttribute("type")).toBe("text")
    expect(hideButtons()).toHaveLength(1)
    await user.click(hideButtons()[0])
    expect(valueInputs()[0]?.getAttribute("type")).toBe("password")
  })

  it("does not let a shown value reach a browser spellchecker", async () => {
    const user = userEvent.setup()
    render(
      <HeaderRows
        rows={[{ name: "Authorization", value: "Bearer abc" }]}
        onChange={vi.fn()}
      />
    )
    await user.click(showButtons()[0])
    expect(valueInputs()[0]?.getAttribute("spellcheck")).toBe("false")
  })

  it("reveals one row without revealing the others", async () => {
    const user = userEvent.setup()
    render(
      <HeaderRows
        rows={[
          { name: "Authorization", value: "Bearer abc" },
          { name: "x-api-key", value: "secret" },
        ]}
        onChange={vi.fn()}
      />
    )
    await user.click(showButtons()[0])
    expect(valueInputs()[0]?.getAttribute("type")).toBe("text")
    expect(valueInputs()[1]?.getAttribute("type")).toBe("password")
  })

  it("disables the toggle while the form is disabled", () => {
    render(
      <HeaderRows
        rows={[{ name: "Authorization", value: "Bearer abc" }]}
        onChange={vi.fn()}
        disabled
      />
    )
    expect((showButtons()[0] as HTMLButtonElement).disabled).toBe(true)
  })

  it("keeps a revealed value revealed when another row is removed", async () => {
    const user = userEvent.setup()
    render(
      <Rows
        initial={[
          { name: "Authorization", value: "Bearer abc" },
          { name: "x-api-key", value: "secret" },
        ]}
      />
    )
    await user.click(showButtons()[1])
    await user.click(
      screen.getAllByRole("button", { name: "Remove this header" })[0]
    )
    expect(valueInputs()).toHaveLength(1)
    expect(valueInputs()[0]?.getAttribute("type")).toBe("text")
  })

  it("hides a newly added row's value", async () => {
    const user = userEvent.setup()
    render(<Rows initial={[{ name: "Authorization", value: "Bearer abc" }]} />)
    await user.click(screen.getByRole("button", { name: "Add header" }))
    expect(valueInputs()).toHaveLength(2)
    expect(valueInputs()[1]?.getAttribute("type")).toBe("password")
  })
})
