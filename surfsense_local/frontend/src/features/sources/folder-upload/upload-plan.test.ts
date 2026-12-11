import { describe, expect, it } from "vitest"

import { planUpload } from "./upload-plan"

function entry(name: string, relativePath: string | null = null) {
  return { file: new File(["x"], name), relativePath }
}

describe("planUpload", () => {
  it("sets online-only cloud shortcuts apart from other unsupported files", () => {
    const paper = entry("overview.md.paper", "Case/overview.md.paper")
    const doc = entry("Plan.GDOC", "Case/Plan.GDOC")
    const notes = entry("notes.md", "Case/notes.md")
    const binary = entry("tool.exe", "Case/tool.exe")

    const plan = planUpload([paper, doc, notes, binary])

    expect(plan.cloudShortcuts).toEqual([paper.file, doc.file])
    expect(plan.unsupported).toEqual([binary.file])
    expect(plan.batches).toEqual([
      { files: [notes.file], relativePaths: ["Case/notes.md"] },
    ])
  })

  it("names only the last suffix: a Markdown file is still uploaded", () => {
    const notes = entry("notes.paper.md")

    const plan = planUpload([notes])

    expect(plan.cloudShortcuts).toEqual([])
    expect(plan.batches).toEqual([{ files: [notes.file], relativePaths: null }])
  })
})
