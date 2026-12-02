---
status: proposed
code:
  - surfsense_local/backend/modules/documents/storage.py
  - surfsense_local/backend/modules/documents/source_figures/layout.py
  - surfsense_local/backend/modules/source_scope/resolve.py
  - surfsense_local/backend/modules/documents/sources.py
  - surfsense_local/backend/worker/ingestion/parsing.py
  - surfsense_local/frontend/src/features/sources/api.ts
  - surfsense_local/frontend/src/features/sources/tree/
  - surfsense_local/frontend/src/features/mentions/
  - www/content/docs/v2/sources.mdx
---

# Videos as sources

A person makes a video with whatever tool they like, adds the file to their
library, and opens it from SurfSense in their system player. The app stores the
file, shows it as a source, and never tries to read, transcribe, embed or play
it.

This is deliberately smaller than video generation: no HyperFrames, no FFmpeg,
no embedded player, no transcoding. The reason is simple: every desktop already
has a video player, and the app has no way to read a video's pictures or sound
today.

## Decisions

| Question | Decision |
|---|---|
| Extensions | `.mp4`, `.mov`, `.webm` |
| Ingest result | `ready` immediately, empty text, zero chunks |
| Selectable for chat/agent | No |
| Studio artifacts | Out of scope; sources only |
| Opening | OS default player through the existing `shell.openPath` path; Docker downloads as it does for every other unviewable file |

## Design

### Admission

`UPLOAD_MIME_BY_SUFFIX` gains:

| Suffix | MIME |
|---|---|
| `.mp4` | `video/mp4` |
| `.mov` | `video/quicktime` |
| `.webm` | `video/webm` |

`validate_upload` gains a `_is_video(path, suffix)` branch:

- `.mp4` and `.mov`: bytes 4 to 8 are `ftyp`.
- `.webm`: the file starts with the EBML header `1A 45 DF A3`.

Bytes that do not match are refused with the existing "file contents do not
match" error. The 500 MB per-file cap and the 200 MB batch target do not change;
a single video over the batch target still travels alone.

The frontend allowlist in `features/sources/api.ts` mirrors the three suffixes,
which covers the picker, drag-and-drop, folder upload and the composer menu.

### Ingest

`markdown_for` returns `""` for `video/*` before the recording and Docling
branches. Like every file, ingest first needs an active embedding index:
`_ingest` calls `require_active_index` before parsing, so with none it raises
`EmbeddingNotChosenError`, the generic failure handler marks the row `failed`,
and the video branch never runs. Video does not bypass that check. With an index,
the pipeline chunks nothing and marks the row ready, so the original file stays
the only file in its document directory and `openOriginal` works unchanged.

`can_hold_figures` also excludes `video/`, so the figures pass never hands a
video to Docling.

### Not a context source

Video rows are visible, renameable, movable, deletable and openable, but never
part of a source scope:

- `resolve_scope` drops `video/*` from both `all` and explicitly named ids, so
  chat, Studio and the agent never receive a video id. Counts leave it out.
- `load_selected_sources` applies the same rule when an API caller names ids
  directly; a video is filtered out rather than making the request fail.
- The frontend treats a video as non-selectable: no working checkbox, excluded
  from `includedDocumentIds`, from folder/top-level tick summaries, from
  `toggleAllIncluded`, from the Studio source checklist, and from @-mentions.

Choosing "no" over a disabled-but-ticked row avoids the current empty-result
sentence ("your knowledge base does not match") and avoids mirroring an empty
file into agent thread folders.

### Presentation

- The row keeps its existing click action: a ready `FILE` with no registered
  viewer opens through `shell.openPath`, i.e. the system player, never an
  in-app frame.
- A small `Video01Icon` sits beside the video row's title so the file type is
  visible at a glance.
- No `video` entry is added to the file-viewer registry. Video must not preview
  in the sidebar.
- Docker keeps downloading the original; that is its equivalent of "open".

## Out of scope

- Video generation, HyperFrames, FFmpeg, transcoding, thumbnails/posters.
- Audio transcription of video, or any searchable text from it.
- A Studio `video` artifact format.
- `.mkv`, `.m4v`, `.avi` and other containers.
- Embedded playback inside SurfSense.

## Tests

Backend:

- `tests/unit/documents/test_upload_validation.py`: the exact suffix set gains
  the three video suffixes; valid `ftyp` and EBML files pass; mismatched bytes
  fail.
- Upload integration: a small fixture `.mp4` becomes `ready` with `content == ""`
  and zero chunks; its original is downloadable; no figures pass is queued.
- Scope integration: `all` and explicit `document_ids` both omit a video.

Frontend:

- `isSupportedSourceFile` accepts the three suffixes; the drop planner does too.
- `use-source-scope`: a video id is never in `includedDocumentIds`; ticking its
  folder or the top level does not count it; select-all leaves it out.
- Row tests: a video row has no enabled checkbox, shows the video icon, and a
  title click calls `onOpen` rather than opening a preview.
- Studio checklist and mention items omit video rows.

Docs:

- `www/content/docs/v2/sources.mdx`: add a "Videos" row to Supported file types
  and one sentence saying videos are stored and opened in the system player,
  not read or searchable.
- `docs/architecture/documents.md`: accepted extensions, the textless ready
  state, and the figures/scope exclusions.
- `python scripts/check_docs.py`.

## Verification

1. `cd surfsense_local/backend && uv run pytest` on the upload, scope and ingest
   files touched, plus their callers.
2. `cd surfsense_local/frontend && pnpm test` on the sources tree, scope,
   mentions and Studio checklist files touched.
3. `python scripts/check_docs.py`.
4. Visual: run `cd surfsense_local/electron && pnpm dev`, add a real `.mp4` from
   the picker, confirm it becomes ready, has no tickable checkbox, and that
   clicking it launches the system player with no in-app frame. Repeat once in
   Docker mode to confirm it downloads.
5. A reviewer subagent checks the final diff for scope leakage, path handling
   and pattern drift before the change is proposed.

## Known gaps

- A video's own content is not searchable; only its filename is.
- No thumbnail or duration is shown.
- Files over 500 MB are refused as for any source.
- A `.mov` without an `ftyp` atom is refused even if a player would open it.
- Docker users get a download, not playback.
