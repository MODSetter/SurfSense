import { describe, expect, it } from "vitest"

import type { WorkspaceDocument } from "../api"
import { indexSources } from "./source-index"
import { visibleRows } from "./visible-rows"

function source(id: number, title: string): WorkspaceDocument {
  return {
    id,
    title,
    document_type: "FILE",
    mime_type: null,
    status: "ready",
    error_message: null,
    created_at: "2026-10-04T00:00:00Z",
    updated_at: "2026-10-04T00:00:00Z",
    folder_id: 1,
  }
}

const library = [{ id: 1, parent_id: null, name: "Library" }]

function shown(filter: string, titles: string[]): string[] {
  const index = indexSources(
    library,
    titles.map((title, at) => source(at + 1, title))
  )
  return visibleRows(index, new Set(), filter).flatMap((row) =>
    row.kind === "document" ? [row.document.title] : []
  )
}

describe("the name filter", () => {
  it.each([
    ["strasse", "Straße.pdf"],
    ["STRASSE", "Straße.pdf"],
    ["straße", "STRASSE.pdf"],
    ["straße", "STRAẞE.pdf"],
    // Lowercasing alone ends a word in ς, so half a word would miss the whole.
    ["ΚΌΣ", "Κόσμος.pdf"],
    ["κόσ", "Κόσμος.pdf"],
    ["κόσμος", "ΚΌΣΜΟΣ.pdf"],
    // Turkish writes i with two letters, İ/i and I/ı.
    ["istanbul", "İstanbul.pdf"],
    ["ığdır", "IĞDIR.pdf"],
  ])("finds, whatever the case, %s in %s", (filter, title) => {
    expect(shown(filter, [title, "Budget.xlsx"])).toEqual([title])
  })

  it("keeps accents apart, as the server does", () => {
    expect(shown("resume", ["Résumé.pdf", "Resume.pdf"])).toEqual([
      "Resume.pdf",
    ])
  })
})
