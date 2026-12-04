import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, screen } from "@testing-library/react"

import { render } from "@/test-utils"

import { SourceMarkdown } from "./source-markdown"

const PNG = "data:image/png;base64,iVBORw0KGgo="

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe("a source's markdown", () => {
  it("renders headings, tables and math", () => {
    const { container } = render(
      <SourceMarkdown
        markdown={
          "# Notes\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\nEuler: $e^{i\\pi}$\n"
        }
      />
    )
    expect(screen.getByRole("heading", { name: "Notes" })).toBeTruthy()
    expect(screen.getByRole("table")).toBeTruthy()
    expect(container.querySelector(".katex")).not.toBeNull()
  })

  it("shows an embedded image and reads every other image as its description", () => {
    const fetchSpy = vi.fn()
    vi.stubGlobal("fetch", fetchSpy)
    const { container } = render(
      <SourceMarkdown
        markdown={`![remote plot](https://example.com/a.png) ![local plot](img/p.png) ![embedded plot](${PNG}) ![page](data:text/html;base64,PGI+)`}
      />
    )
    const images = [...container.querySelectorAll("img")]
    expect(images.map((image) => image.getAttribute("src"))).toEqual([PNG])
    expect(container.textContent).toContain("remote plot")
    expect(container.textContent).toContain("local plot")
    expect(fetchSpy).not.toHaveBeenCalled()
  })

  it("sanitizes raw HTML: no script, no handler, no remote image", () => {
    const { container } = render(
      <SourceMarkdown
        markdown={`<script>window.ran = true</script>\n\n<img src="${PNG}" alt="ok" onerror="window.ran = true"> <img src="https://x.test/y.png" alt="tracker"> <a href="javascript:alert(1)">bad</a>`}
      />
    )
    expect(container.querySelector("script")).toBeNull()
    expect(container.querySelector("[onerror]")).toBeNull()
    expect(container.querySelectorAll("img")).toHaveLength(1)
    expect(container.querySelector('a[href^="javascript"]')).toBeNull()
  })

  it("shows front matter as metadata, not as a heading", () => {
    render(
      <SourceMarkdown
        markdown={"---\ntitle: Week 3\nformat: html\n---\nBody"}
      />
    )
    expect(screen.queryByRole("heading")).toBeNull()
    expect(screen.getByText("title")).toBeTruthy()
    expect(screen.getByText("Week 3")).toBeTruthy()
    expect(screen.getByText("Body")).toBeTruthy()
  })

  it("offers to copy a code block, not to download it as a second file", () => {
    render(<SourceMarkdown markdown={"```julia\nprintln(42)\n```"} />)
    expect(screen.queryByRole("button", { name: "Download file" })).toBeNull()
    expect(
      screen.getAllByRole("button", { name: /copy/i }).length
    ).toBeGreaterThan(0)
  })
})
