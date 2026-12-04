---
status: proposed
code:
  - surfsense_local/backend/modules/documents/storage.py
  - surfsense_local/backend/worker/ingestion/parsing.py
  - surfsense_local/frontend/src/features/sources/api.ts
  - surfsense_local/frontend/src/features/file-viewers/
---

> Jupyter, Quarto, Pluto.jl, marimo and Livebook notebooks can be uploaded as sources. Their text is indexed for search, chat and citation, and the preview panel shows them cell by cell with the outputs already saved in the file. Nothing in a notebook is run, and showing one makes no network request.

## Why

Notebooks are how many students and researchers keep notes that mix prose, code and results. That is the audience the README describes ("an open-source NotebookLM alternative"). Today SurfSense refuses them: `.ipynb` and `.qmd` are not in the upload allowlist ([`storage.py`](../../surfsense_local/backend/modules/documents/storage.py)) or its client mirror ([`api.ts`](../../surfsense_local/frontend/src/features/sources/api.ts)). Nothing under `surfsense_local/` or `docs/` mentions Jupyter or Quarto.

## What changes

| | Today | With this |
|---|---|---|
| Upload `.ipynb`, `.qmd`, `.livemd` | refused | accepted as `FILE` sources |
| Upload a Pluto `.jl` or marimo `.py` | an ordinary file | recognised as a notebook by its markers; files without the markers are unchanged |
| Indexed text | none | deterministic Markdown: markdown cells as written, code cells fenced in the notebook's language, text outputs labelled; never base64 or raw HTML |
| Preview panel | no viewer | one notebook viewer in the MIME-keyed registry of [source preview](source-preview.md) |
| Outputs | — | shown as saved: images as `data:` URIs, HTML sanitized the way the citation panel sanitizes it, plain text. JavaScript and widget outputs show a placeholder |
| Formats that save no outputs (`.qmd`, Pluto, marimo) | — | source only, with one line explaining that outputs are not saved in this format |

## Decisions

- **Nothing runs.** No kernel, no runtime, no Quarto render. Outputs are what the file already contains. [ADR 0039](../adr/0039-document-scripts-run-without-approval.md)'s runner is not involved.
- **No frame.** HTML outputs are sanitized inline with the citation panel's untrusted plugin set (`UNTRUSTED_REHYPE_PLUGINS` in `streamdown-config.tsx`), not shown in an [ADR 0066](../adr/0066-web-pages-are-html-the-model-writes-without-network.md) frame. Frame navigation is blocked only in Electron, so the Docker build would lack the guard, and a frame would let output scripts run.
- **No network.** Remote and relative images show their alt text, as in citations. This follows [ADR 0017](../adr/0017-egress-off-by-default.md) and asks no consent question.
- **One corpus.** A notebook is a `FILE` row with an extracted body, with no new `document_type` ([ADR 0003](../adr/0003-artifacts-as-documents.md)). It is read-only, deduplicated by bytes, and can be renamed, moved and deleted like any file.
- **The click shows the original**, as [source preview](source-preview.md) decides. The index reads the extracted Markdown; the user sees the notebook's own cells.
- **A deterministic reader, not Docling**, in the spirit of [ADR 0059](../adr/0059-a-born-digital-pdf-is-read-from-its-text-layer.md).
- **Cells keep their identity** (order, id and language) in both the view and the index. That costs nothing now and leaves room for per-cell actions later, without adding any extension point.

## Formats

| Format | Recognised by | Outputs |
|---|---|---|
| Jupyter `.ipynb` (nbformat 4) | extension, then a JSON parse; anything else is rejected with a reason | saved in the file |
| Quarto `.qmd` | extension; ` ```{lang} ` cells and `#\|` options kept | none; render to `.ipynb` to see them |
| Pluto.jl `.jl` | `### A Pluto.jl notebook ###` header and `# ╔═╡` cell markers | none |
| marimo `.py` | `import marimo` with `app = marimo.App(`; one cell per `@app.cell` | none |
| Livebook `.livemd` | extension; Markdown with Elixir cells | none |

An `.ipynb` takes its language from its kernelspec. Highlighting must work for Julia, Rust (evcxr), Haskell (IHaskell), Nix (xeus-lix), Dart, TypeScript (`deno jupyter`) and Python, all of which Shiki already has. An unknown language shows as plain text. Folder upload skips `.ipynb_checkpoints/` and `.quarto/`.

## Work

1. **The Markdown viewer.** This is step 3 of [#2077](https://github.com/MODSetter/SurfSense/issues/2077) for MD, so it needs no proposal and goes in a separate small PR. It renders with the citation panel's untrusted settings, shows front matter as a metadata block, and has a Source toggle. Notebooks reuse it for their markdown cells.
2. **Upload and index.** Add the allowlist entries on both sides, the folder-upload skips, the parse branch for the five formats, and the truncation rules.
3. **The notebook viewer** in the file-viewer registry.
4. **Docs.** `architecture/documents.md`, the user docs, and an ADR at ship time: *a notebook's saved outputs are shown as saved and never run; HTML outputs are sanitized inline, not framed.*

Each step also adds its interface strings to the translation catalogs.

## Not in scope

- **Running code, in any form.**
- Pairing a `.qmd` with Quarto's `_freeze/` or `_site/` output.
- Jumping from a citation to a cell.
- Interactive outputs.
- R Markdown, MyST, nbformat 3, and Observable or percival files.
- Editing notebooks in the app.

## Risks

- **Sanitizer gaps.** Notebook HTML is untrusted, so the proposal reuses the existing sanitize pass rather than writing a new one.
- **Size.** Notebooks with many embedded images can be large. Size caps are set before the viewer ships.
- **Two readers of one format.** The server extraction and the client viewer can drift apart, so they share test fixtures.
