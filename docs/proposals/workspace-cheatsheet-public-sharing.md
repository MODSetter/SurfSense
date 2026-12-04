---
status: accepted
---

# Public artifact sharing for AWS Exam Prep

**Shipped in `0037` and the Studio panel.** One artifact, one revocable token, no login and no account: `/notebook/<token>` is a server-rendered read-only page, `/public/notebooks/<token>` is the same copy as JSON, and `/public/notebooks/<token>/files/<role>` serves that artifact's files. A share is pinned to its artifact `generation`, so a regenerate makes the old link `404`; re-sharing rotates the token; stopping sharing is idempotent. The public workspace view below was not built and remains a separate proposal. The architecture lives in [`studio.md`](../architecture/studio.md#public-links) and [`data-model.md`](../architecture/data-model.md#artifact_shares).

## What

Add an opt-in, read-only public link for one **SurfSense Studio artifact**, backed by a reproducible **AWS Exam Prep Cheat Sheet**. Sharing sources is separate and not required for artifact sharing. The user should not have to publish the whole workspace, its sources, chats, or other artifacts.

Suggested workspace name: **AWS Exam Prep**. Suggested Cheat Sheet title: **AWS Certified AI Practitioner AIF-C01 Cheat Sheet**. The currently recovered Comic is only a short **AI Practitioner** example and is not an AWS Cheat Sheet.

## Why

SurfSense is local-first, but its current `workspaces` schema has no visibility field and its `artifacts` schema has no public-sharing grant. The workspace can be renamed, but that does not create a shareable URL. Public links are currently available only in the self-hosted legacy web stack, which shares a **chat snapshot**, not the entire workspace.

The goal is a finished artifact link suitable for embedding in a blog post, plus a separate, explicitly selected public workspace view if desired. NotebookLM's public-notebook experience is useful research context, but SurfSense should make the narrower artifact-sharing boundary explicit.

## Requirements

### Cheat sheet artifact

- A reusable recipe can generate an AWS exam-prep Cheat Sheet from selected, ready sources.
- Content is source-grounded and separates **AWS facts**, **personal notes**, and **not-yet-verified material**.
- Generated output excludes unrelated AI Practitioner-only images, failed artifacts, processing rows, raw source-only pages, and unrelated app output.
- The user can curate which sources and generated output are included. A short “not for certification-grade advice” or “check current AWS documentation” notice is appropriate where useful.

### Separate public scopes

1. **Public artifact link** — shares exactly one immutable artifact version; no workspace sources or chats are implied.
2. **Public workspace view** — separately opts in to selected ready sources and/or artifacts, with no model access, editing, or mutation.

Do not infer either scope from a public artifact link.

### Public artifact behavior

- Revocable, unguessable share token; no secret is reused as the token.
- Revocation takes effect before new reads; already-served content cannot be recalled.
- Public view is read-only and does not expose workspace IDs, local paths, source URLs, prompts, metadata, or artifact IDs that reveal unrelated content.
- Only selected artifact files are reachable through share-scoped endpoints; no access to `/workspaces/{id}/...`, `/artifacts/{id}/...`, or source-original endpoints is granted.
- Public artifacts should require no SurfSense account; local app state should never be mutated by public reads.
- Sharing selected sources is independent of artifact sharing and must not be implied.
- Sharing off by default. Expiry is optional per link; a link past its `expires_at` answers `404`.

### Local-first boundary

SurfSense runs on `127.0.0.1`. A blog-embedded public link therefore requires either:

1. an explicitly hosted SurfSense instance, or
2. a separate, deliberate exported static artifact/public site.

A local-only link is not publicly reachable from another device and must never be presented as if it were. Public sharing must not silently upload workspace content. No automatic sync, cloud service, or network egress is part of this proposal.

### NotebookLM comparison and compatibility, not contract

**Terminology.** NotebookLM/Gemini Notebook calls sharing **Share**, notebook access **Anyone with a link**, **Public**, or **Restricted**, and the copy action **Copy link** or **Copy link to chat view**. **Cheat sheet** is a separate Studio output type, not a sharing-label. The original NotebookLM product is now called **Gemini Notebook**.

**Current NotebookLM contract.** Public-notebook viewers can inspect shared sources, ask questions, and view owner/editor-generated outputs without editing source content. Consumer NotebookLM requires a Google account for notebook access; shared artifacts can be viewed without signing in. **Anyone with a link** restricts access to link holders; **Public** additionally makes a notebook eligible for search. Owners/editors manage sharing; revocation invalidates previously generated links; edits need not require a new link. **Chat View** hides sources/artifacts but does not completely revoke underlying access. Featured notebooks are curated public notebooks, not ordinary artifact sharing. Source: [Google public notebooks](https://support.google.com/notebooklm/answer/16322204); [Google notebook sharing](https://support.google.com/notebooklm/answer/16206563).

**SurfSense contract.** SurfSense is **not NotebookLM-compatible**. It may offer the narrower artifact-only scope above and a separately selected public workspace view. **Public artifact links do not require a SurfSense account**; source inspection, question answering, artifact generation, cloning, and editing are separate capabilities, not implied by artifact sharing. **Anyone with a link** and **Public** are distinct choices. **Chat View** is a separate presentation layer, not an access boundary. A SurfSense **Public workspace view** must not imply chat generation. **AWS content is not certification-grade advice**; verify current AWS documentation and official exam guides.

**NotebookLM URL shape.** NotebookLM uses `https://notebook.google.com/notebook/<notebook-id>`. A SurfSense link must use a SurfSense-controlled origin. Recommended SurfSense form: `https://<surfsense-origin>/notebook/<unguessable-share-token>`. A local-only app is not externally reachable; a hosted SurfSense instance or deliberate static export is required. This is not a promise of NotebookLM URL compatibility.

## Current state

- `artifact_shares` (revision `0037`) holds one optional link per artifact: a unique 32-byte token, the artifact `generation` it was made from, `expires_at`, `revoked_at` and timestamps.
- `/artifacts/{artifact_id}/share` creates, rotates or stops the link; `/notebook/{token}`, `/public/notebooks/{token}` and `/public/notebooks/{token}/files/{role}` read it without a session.
- The public page is server-rendered HTML with no script; the JSON carries only `title`, `format`, `content`, file `role`/`mime_type`/`size_bytes` and `shared_at`.
- The Studio artifact header has a **Share** action with **Copy link**, **Replace link** and **Stop sharing**, and warns when the address is loopback.
- `docs/architecture/studio.md`, `docs/architecture/data-model.md` and `docs/architecture/egress.md` describe the behavior.
- The local workspace is named **AWS Exam Prep**.
- The Comic artifact 6 was named **Training Data vs. Trained Model**, was `ready` with a one-page PDF, and was an AI Practitioner artifact, not an AWS Cheat Sheet; it and the unrelated image artifact were deleted during the workspace cleanup.
- The source `certified-ai-practitioner` source folder contains AWS Certified AI Practitioner source material. A broader AWS syllabus and sources for Cloud Practitioner and other AWS exams are not present yet.
- Legacy SurfSense has a separate `surfsense_web` public-chat implementation using immutable snapshots and `/api/v1/public/{share_token}` routes. That implementation shares chat snapshots and selected artifacts, **not** a workspace or source tree. The hosted service closure does not make it part of `surfsense_local`. Legacy reference: `MODSetter/SurfSense@legacy`, commit `1ce80fb624e842ec708c8ad07797666f660e0744`.

## Scope

### In scope

- Share/Unshare public read-only artifact UI and a copyable link.
- Revocable share token and share-scoped public read API.
- `GET /notebook/<unguessable-share-token>` on a SurfSense-controlled origin, with no login requirement.
- One immutable artifact version and its selected public files.
- Explicitly selected public workspace view, if implemented separately.
- AWS Exam Prep Cheat Sheet recipe and curated source set.
- Tests for consent, token revocation, scope isolation, invalid/expired token, repeated public reads, and no source/chat leakage.
- Architecture and user documentation updates in the same change.

### Out of scope

- Chat sharing, chat snapshots, or public question answering.
- Public editing, comments, cloning, model calls, source uploads, or automatic syncing.
- A hosted SurfSense service or public relay.
- Importing Apple Notes, cleaning the user's blog, or deciding which user-authored links are relevant.
- Publishing the separate Comic **#2475**.
- Reusing PR **#2496** for this feature.

## DRY design

Keep one artifact/version/file model and one artifact renderer/viewer. Add a small share-token lookup layer and a public read-only adapter; do not create a second artifact type or a parallel public Cheat Sheet renderer.

For a hosted implementation, reuse the public snapshot approach from legacy `surfsense_web`, but explicitly narrow it to artifacts. A hosted public-workspace mode must not imply legacy chat sharing. The AWS Cheat Sheet uses the existing Studio artifact pipeline and sources; it is not a separate public-content database. No automatic syncing is part of v1.

## Edge cases

- Missing, malformed, revoked, or expired token returns `404`, without revealing whether workspace/artifact exists. A valid token can be used repeatedly until revoked or expired.
- Public reads never return `source_url`, source-original file URLs, local paths, `document_metadata`, raw source scope, `opencode_session_id`, `claude_session_id`, `cloud_id`, or private chat data.
- Artifact file role validation, MIME handling, safe filename handling, storage-key rejection, range requests, missing-file behavior, and `Cache-Control` are tested.
- Public routes do not accept workspace IDs, document IDs, source names, chat thread IDs, or model parameters.
- Revocation is idempotent. Re-sharing creates a fresh token; stale tokens cannot be replayed.
- Concurrent reads are safe; sharing state changes atomically.
- Unrelated artifacts, sources, notes, artifact metadata, and processing/failed outputs are never included.
- Repeated public reads do not create or mutate local workspace state.
- Local-only mode must clearly say that external viewers cannot reach the URL; hosted/public mode requires explicit confirmation and separate network policy.
- A failed source does not silently disappear from the Cheat Sheet; generation reports incomplete coverage or excludes it visibly.
- `404`/`410` behavior and security headers are defined.

## Decisions

1. **Artifact sharing first.** A public link to one Studio artifact is a different and smaller feature than public workspace sharing.
2. **Workspace sharing separate.** A public workspace view must explicitly select visible sources/artifacts and remain read-only.
3. **Not NotebookLM parity by default.** Current NotebookLM behavior is research context; SurfSense's local-first boundary and narrower share scope are authoritative for this proposal.
4. **No implicit egress.** Local app content is not uploaded merely because a public link is displayed.
5. **Curate generated content.** Unrelated Comic outputs and non-informative images are excluded from the AWS Cheat Sheet.
6. **Use existing abstractions.** No second public Cheat Sheet pipeline.

## Alternatives considered

- **Share entire workspace:** rejected for v1 because sources, chats, artifacts, and local-only data have different privacy boundaries.
- **Use artifact ID as public token:** rejected because IDs are enumerable and are not revocable secrets.
- **Static export only:** supported as a deployment choice, not a replacement for an in-app share feature.
- **Copy legacy public-chat implementation wholesale:** rejected because legacy shares chats, not SurfSense workspaces, and has different storage/runtime assumptions.
- **Manual blog curation only:** insufficient because it does not provide a revocable in-app link or repeatable sharing contract.

## Seams

- Workspace persistence: add public-sharing state separately from workspace identity.
- Artifact persistence: add sharing state to an immutable artifact version, not artifact content.
- Public router: share-scoped read-only API; no authenticated mutation on public routes.
- UI: one artifact **Share** action plus copy/revoke; optional workspace **Share view** flow.
- Public viewer: reuse existing artifact renderer.
- Cheat sheet generation: reuse existing Studio artifact creation and source selection.

## Implementation order

1. Proposal reviewed as a docs-only PR.
2. Failing tests for public read isolation, then share-token creation and revocation.
3. `0037` schema and the service-layer share operations.
4. Share-scoped public routes for the page, the JSON and the artifact's files.
5. Studio **Share** UI with copy, replace and stop, and the loopback warning.
6. AWS Exam Prep Cheat Sheet generated from the ready AI Practitioner sources.
7. `docs/architecture/studio.md`, `docs/architecture/data-model.md`, `docs/architecture/egress.md` and user docs updated.
8. Backend and frontend tests, migration drift, Ruff, docs check and a live read of the public page.

## Verification

- Shared artifact opens without login in a clean browser profile.
- Revoked token stops working; unrelated artifact/source/workspace data remains inaccessible.
- Public read does not create sources, messages, jobs, or workspace changes.
- Local-only links are not misrepresented as remotely accessible.
- Cheat Sheet contains only selected, source-grounded AWS content.
- Existing artifact and workspace tests remain green.

## Sources checked

- SurfSense `docs/architecture/studio.md`, `docs/architecture/data-model.md`, `docs/architecture/egress.md`, and `docs/architecture/legacy.md`.
- Current `surfsense_local` workspace/artifact schemas and packaged app API.
- Legacy `surfsense_web/components/new-chat/chat-share-button.tsx`, `surfsense_web/components/public-chat-snapshots/public-chat-snapshots-manager.tsx`, `surfsense_backend/app/routes/public_chat_routes.py`, `surfsense_backend/app/services/public_chat_service.py`, and `surfsense_web/lib/chat/thread-persistence.ts`.
- Current NotebookLM public-notebook documentation: <https://support.google.com/notebooklm/answer/16322204>.
- NotebookLM public/shared artifact behavior, used as comparison only: <https://notebooklm.link/en/blog/notebooklm-share-notebook-2026> and <https://blog.google/innovation-and-ai/models-and-research/google-labs/notebooklm-public-notebooks>.
- SurfSense legacy public-sharing announcement: <https://www.reddit.com/r/SurfSense/comments/1r1s3ki/surfsense_v0013_public_sharing_image_generation>.
