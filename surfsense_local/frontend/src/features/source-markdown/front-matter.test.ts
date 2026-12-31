import { describe, expect, it } from "vitest"

import { splitFrontMatter } from "./front-matter"

describe("front matter", () => {
  it("takes the leading block as keys, and the body starts after it", () => {
    const split = splitFrontMatter(
      "---\ntitle: Week 3\nformat: html\n---\n# Intro\n"
    )
    expect(split.frontMatter).toEqual([
      { key: "title", value: "Week 3" },
      { key: "format", value: "html" },
    ])
    expect(split.body).toBe("# Intro\n")
  })

  it("keeps a nested value with the key above it", () => {
    const split = splitFrontMatter(
      "---\nformat:\n  html:\n    toc: true\njupyter: julia-1.10\n---\nBody"
    )
    expect(split.frontMatter).toEqual([
      { key: "format", value: "  html:\n    toc: true" },
      { key: "jupyter", value: "julia-1.10" },
    ])
  })

  it("leaves a file without a leading block alone, rules included", () => {
    const text = "Intro\n\n---\ntitle: not front matter\n---\n"
    expect(splitFrontMatter(text)).toEqual({ frontMatter: null, body: text })
  })
})
