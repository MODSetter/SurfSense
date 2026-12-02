# Context: video files as sources

Gathered 2 Dec 2026 from `main` at `5d9e1294f`. Read-only research; no code changed.

## Intent

A person makes a video however they like, adds the `.mp4`/`.mov`/`.webm` to their
library, and opens it from SurfSense in the system player. No embedded player, no
transcoding, no generated video, no HyperFrames.

## What already works

- **Opening any source with the OS is format-agnostic.** `sources.openOriginal`
  calls `window.surfsense.openDocument` → `ipcRenderer.invoke("documents:open")`
  → `managedOriginalPath()` → `shell.openPath`. The Electron side deliberately
  does not mirror the backend allowlist, so a stored `.mp4` would already open.
  - `surfsense_local/frontend/src/features/sources/use-sources.ts:234-259`
  - `surfsense_local/frontend/src/lib/api.ts:9-20`
  - `surfsense_local/electron/src/preload/index.ts:43-44`
  - `surfsense_local/electron/src/main/index.ts:226-241`
  - `surfsense_local/electron/src/main/document-files.ts:26-56`
- **A ready source with no text is already a valid state.** `chunking.chunk("")`
  returns `[]`, indexing writes no chunks, and `finish_job(..., READY,
  content="")` is accepted. An empty note reaches the same state.
  - `surfsense_local/backend/worker/ingestion/pipeline.py:50-73`
  - `surfsense_local/backend/worker/ingestion/chunking.py:24`
- **The source row already falls through to OS open.** `previewable` is false for
  a MIME not in the file-viewer registry (only `application/pdf` today), so the
  title action is `onOpen` when the row is a ready `FILE`.
  - `surfsense_local/frontend/src/features/sources/tree/document-row.tsx:99-104`
  - `surfsense_local/frontend/src/features/file-viewers/registry.tsx:13-24`
  - `surfsense_local/frontend/src/features/sources/tree/source-tree.tsx:130-145`
- **Docker degrades already**: opening becomes downloading the original, which is
  the only equivalent without a desktop shell. `download-original.ts`.

## What blocks video today

| Layer | File | Today |
|---|---|---|
| Server suffix/MIME allowlist | `surfsense_local/backend/modules/documents/storage.py:27-56` | no video suffixes or MIME types |
| Server content validation | `storage.py:71-92` | `validate_upload` has no video branch; raises "not supported" |
| Upload route | `backend/modules/documents/router.py:225-349` | fine once validation returns a MIME |
| Ingest dispatch | `backend/worker/ingestion/parsing.py:32-56` | unknown file goes to Docling; a video would fail |
| Figures eligibility | `backend/modules/documents/source_figures/layout.py:33-37` | only excludes `text/` and `audio/`; a video would be handed to Docling |
| Frontend picker/drop mirror | `surfsense_local/frontend/src/features/sources/api.ts:37-69` | no video extensions; drives picker, drop planner and composer |

## Downstream behaviour for a ready, textless source

- Retrieval is chunk-based: no chunks, no hits. No crash.
  `surfsense_local/backend/shared/search.py:35`.
- Chat shows its "knowledge base does not match" sentence when no hits and
  nothing is still indexing, which is misleading if a video were selectable.
  `backend/modules/chat/prompt.py:94-104`.
- `resolve_scope` selects every READY source, so a video would count as ticked
  and groundable. `backend/modules/source_scope/resolve.py:102-103`.
- `load_selected_sources` refuses only non-READY ids, so an explicitly named
  video passes. `backend/modules/documents/sources.py:10-37`.
- Agent thread sync mirrors only `content IS NOT NULL`; `""` mirrors an empty
  file, `None` is omitted. `backend/modules/agent/thread_folder/sync.py:105-131`.
- Agent page/workbook/data tools already refuse non-image, non-paged and
  non-spreadsheet files, so they are safe.
- Source UI gates selection on `status === "ready"` only, so a video would show a
  working checkbox and a mention item unless explicitly excluded.

## Verified seams for tests

- `surfsense_local/backend/tests/unit/documents/test_upload_validation.py:22-49`
  pins the exact supported suffix set.
- `surfsense_local/backend/tests/integration/` holds upload and scope tests.
- `surfsense_local/frontend/src/features/sources/tree/use-source-scope.test.ts`
  and `.../source-tree.test.tsx` cover ticks, scope payloads and row actions.

## Constraint

The repo ships no FFmpeg and no video pipeline (`surfsense_local/backend/pyproject.toml:33`).
That stays true: this change stores bytes and opens them externally.
