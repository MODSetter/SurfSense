# Desktop app overview

> **SurfSense's own servers are not running since 27 Nov 2026, kept for a relaunch** ([ADR 0092](../adr/0092-surfsense-is-free-and-licensing-is-off.md)). The app is free and calls no licence server; web search goes only to a SearXNG server the user names, or through WebRouter to keyless search vendors once the user turns it on.

SurfSense is a desktop app for research over your own documents: add files, ask questions that are answered with citations into them, and turn them into deliverables such as summaries, slides, quizzes and podcasts. It serves one person on one machine and works offline: the parser, the embedding model and the model runtimes run locally, and everything the app knows lives on this machine, in one SQLite file and the files under its data directory. This page is the map of `surfsense_local/`; each feature has its own page, listed at the end.

**Code:** [`surfsense_local/backend/`](../../surfsense_local/backend/), [`surfsense_local/frontend/`](../../surfsense_local/frontend/), [`surfsense_local/electron/`](../../surfsense_local/electron/)
**Decisions:** [ADR 0004](../adr/0004-desktop-app-is-its-own-tree.md), [ADR 0005](../adr/0005-hand-written-migrations.md), [ADR 0008](../adr/0008-two-job-queues.md), [ADR 0009](../adr/0009-freshness-by-invalidation.md), [ADR 0011](../adr/0011-llama-cpp-local-runtime.md), [ADR 0017](../adr/0017-egress-off-by-default.md), [ADR 0070](../adr/0070-opt-in-id-less-update-checks-and-usage-statistics.md)

## Bird's-eye view

A file is uploaded, parsed to markdown, cut into passages and embedded. A chat turn retrieves the passages nearest the question, and a model answers from them, citing each one. A Studio job hands the selected documents' text to a model and stores the result as a document, with a file for ten of its twelve formats. Every design choice follows from who this is for:

- **One user.** There are no accounts, no auth and no users table. The API binds to `127.0.0.1` and accepts any origin, because the packaged renderer loads from `file://`.
- **Offline.** Docling parses, bge-small embeds on onnxruntime, llama-server generates text, sd-server generates images and audio.cpp's server voices podcasts, all on this machine. Remote destinations (Hugging Face for model search and downloads, TDF's archive for the optional [Office pack](office-pack.md), SurfSense's [plugin host](plugin-host.md), SurfSense's license server for a renewed license file and the [job packs](jobs.md#delivery) a license includes, and each remote host a connection points at) stay off until the user allows them ([`egress.md`](egress.md)). The app carries no analytics SDK and no crash reporting. With the user's yes, it checks GitHub for a signed update once a day and sends a daily usage report in ranges to `usage.surfsense.com` (with the week's counts once a week, and in the install's first week on every report and at each new setup step), neither with an ID ([`updates.md`](updates.md), [`usage-statistics.md`](usage-statistics.md)).
- **SQLite.** `surfsense.db` holds every table, the search index included: FTS5 for keywords, sqlite-vec for vectors. `huey.db` holds the job queues. Next to the hosted stack there is no Postgres or Zero, no Celery or Redis, no LangGraph and no Docker.

## Processes

```text
Electron main ─┬─ api            FastAPI on 127.0.0.1, free port    ─┐
               ├─ worker-ingest  Huey consumer, "ingest", 1 thread   ├─ surfsense.db, huey.db
               ├─ worker-studio  Huey consumer, "studio", 4 threads  │
               ├─ worker-plugins Huey consumer, "plugins", 4 threads ─┘
               ├─ llamacpp       llama-server in router mode
               ├─ sdcpp          sd-server, started once an image model is chosen
               ├─ audiocpp       audiocpp_server, started once the API names an audio model
               ├─ audiocpp-transcription  the same binary, started once the API names a speech model
               └─ opencode       opencode serve, started once the API writes its configuration

BrowserWindow (Vite SPA) ── HTTP ──> api
api ── admission ── HTTP ──> llama-server, remote OpenAI-compatible endpoints
worker-studio, opencode ── POST /internal/models/text/generate, /agent/model/v1 ──> api
worker-studio ── HTTP ──> sd-server, audiocpp, remote image and speech endpoints
worker-plugins ── HTTP ──> each site and www.youtube.com, the links added from the web
api ── HTTP ──> the SearXNG server the user names or WebRouter's search vendors, each site and www.youtube.com: a search in Add from the web, the agent's web tools
worker-ingest, worker-studio, worker-plugins ── POST /internal/events ──> api ── SSE /workspaces/{id}/events
```

- Electron's main process starts five sidecars at boot and supervises them ([`sidecars/boot.ts`](../../surfsense_local/sidecars/boot.ts), [`sidecars/`](../../surfsense_local/sidecars/)): the API, one Huey worker per queue, and llama-server. Packaged builds run frozen binaries from the app's resources; `pnpm dev` runs `main.py` and `worker.py <queue>` on the backend's `.venv` interpreter, synced by `predev`'s own `uv run` scripts. Not through `uv run`: Windows kills Electron's children with it but not theirs, so after a Ctrl-C the last session's Studio worker, still reading the queue, took the next jobs.
- llama-server starts whenever its pinned build is staged, in dev too (`pnpm build:llamacpp`, which `predev` runs). It reads per-model arguments from a preset file once at startup, so Electron restarts it when the API rewrites that file ([`local-models/runtime.md`](local-models/runtime.md)).
- sd-server takes its model as startup arguments, so it cannot start at boot. Whenever its pinned build is staged, in dev too (`pnpm build:sdcpp`, which `predev` runs), `watchImageModel` asks the API every 5 seconds which files to run, and starts, restarts or stops it on a change. The API names a model only while a Studio job needs one and for up to 5 minutes after, so its weights are not held beside the chat model all session ([`studio.md`](studio.md#the-image-path)).
- audiocpp_server refuses an empty model list, so it starts only once the API has written `audio/server.json` under the data directory, in dev too (`pnpm build:audiocpp`, which `predev` runs). On Windows and Linux that script compiles audio.cpp, and without a C++ toolchain the app runs without local audio ([packaging](packaging.md)). Electron checks that file every 5 seconds and restarts the server when it changes. Electron sets the machine-wide flags: the CPU backend, half the logical cores up to 8, one loaded model, and an unload after 5 idle minutes. The API writes that file whenever an audio model is installed or deleted, and at startup ([`local-models/catalog.md`](local-models/catalog.md)). The Studio worker voices podcasts there, at `SURFSENSE_LOCAL_AUDIO_BASE_URL`, and unloads the model when a podcast ends ([`studio.md`](studio.md)).
- The same `audiocpp_server` runs a second time as `audiocpp-transcription`, for speech recognition, from its own `audio/transcription.json` and on its own port, so a voice install, a podcast's unload or a busy voice model never touches it ([ADR 0056](../adr/0056-speech-recognition-runs-on-a-second-audiocpp-server.md)). Electron checks that file every 5 seconds: it starts the server once the file is there, restarts it when the file changes and stops it when the file goes. It takes the voices' flags, with no eSpeak. Unlike the voices' server it is restarted after a crash, at most once every 10 seconds, and left stopped after 3 crashes in 5 minutes until the file changes. The API alone is told its address, `SURFSENSE_LOCAL_TRANSCRIPTION_BASE_URL`. The API writes that file once a speech recogniser is downloaded, and only when its bytes change ([catalog](local-models/catalog.md)), so the server runs only then. The API's transcription routes are its only caller, one request at a time through one gate ([admission](local-models/admission.md#speech-recognition)).
- Only the API gates the window. Electron waits up to 60 seconds for `/health` and gives up at once if the API exits. Giving up shows an error dialog, in English, with the reason and the last three lines of the API's output (a failed migration snapshot is named there), then quits ([`startup-failure/`](../../surfsense_local/electron/src/main/startup-failure/)); the log, kept only in memory, goes with the app ([about](about.md#known-gaps)). llama-server is best-effort; its state shows through `/llm/providers`.
- opencode, the agent's engine, starts only once the API has written `agent/opencode.json` under the data directory, in dev too (`pnpm build:opencode`, which `predev` runs, stages it unless `SURFSENSE_LOCAL_OPENCODE_ENABLED=0`: [agent](agent.md)). Electron checks for that file every 2 seconds: it starts opencode once the file is there, stops it when the file goes, and restarts it after a crash with a growing delay, stopping after three quick exits until the API writes the file again ([agent](agent.md#from-a-thread-to-a-running-opencode)). A rewrite does not restart it: opencode watches the file and loads it again ([agent](agent.md#from-a-thread-to-a-running-opencode)). Electron removes the file at boot, so each run's API writes its own. At boot Electron picks opencode's port and a random password, which it passes to the API alone as `SURFSENSE_LOCAL_OPENCODE_URL` and `SURFSENSE_LOCAL_OPENCODE_PASSWORD`. opencode's environment is built from a few system variables rather than inherited, with its home and XDG folders under `agent/opencode/`, its own fetches switched off and its proxy pointed at the discard port ([`sidecars/opencode.ts`](../../surfsense_local/sidecars/opencode.ts)). `serve` keeps running when its parent is killed, so Electron records the pid, port and password in `agent/opencode-process.json`, and the next boot stops a recorded process that accepts that password and reports that pid as its own.
- Before a quit, whether from the menu or by closing the last window, Electron asks the API how many chat replies are being written; with any, it asks the person, and on Quit has the API store each reply before anything is stopped ([chat](chat.md#runs)). Cancel keeps the app open.
- On macOS and Linux each child runs in its own process group. On quit Electron sends SIGTERM and, after 5 seconds, SIGKILL; the group is also killed as soon as the sidecar itself exits, because a child that ignores SIGTERM would outlive the app. On Windows it kills the process tree. A single-instance lock hands a second launch to the first window, because two sets of sidecars would fight over the SQLite file.
- The Python sidecars are configured through `SURFSENSE_LOCAL_*` variables: the API's host and port, the data and models directories, the llama-server and sd-server addresses, the images folder, audio.cpp's address and folder where it is staged, and `SURFSENSE_LOCAL_SECRET`, the key that encrypts stored API keys ([`connections.md`](connections.md)). No other sidecar receives the secret. The API alone also gets `SURFSENSE_LOCAL_SHELL_PID`, Electron's own pid, the root of what Settings › Resources counts as the app ([`resource-usage.md`](resource-usage.md)), and the speech recognition server's address.
- Every Python sidecar runs with `OPENBLAS_NUM_THREADS=1` unless the user set a count ([`sidecars/python.ts`](../../surfsense_local/sidecars/python.ts)). numpy's OpenBLAS commits a buffer per CPU thread as it loads, before any matrix is multiplied: 491 MB of page-file-backed memory per process on a 16-thread CPU, measured, and the workers import numpy at boot. No sidecar multiplies matrices large enough to want a second thread; torch, onnxruntime and OpenCV keep their own pools.
- A worker that has done work, has run nothing for five minutes and holds 400 MB or more exits with code 75 through Huey's own graceful stop, and the supervisor starts it again at once rather than reporting a crash ([`worker/fresh_start.py`](../../surfsense_local/backend/worker/fresh_start.py), `freshStartExitCode` in [`sidecars/supervisor.ts`](../../surfsense_local/sidecars/supervisor.ts)). Only a new process gives back what Docling, torch and the OCR models took: dropping them in process returned 160 of 1,620 MB, while a new worker holds about 80 MB. The next import loads its models again, as the first after launch does. A pending job waits in `huey.db` the few seconds the new worker takes to start, and a paused import is pending, never processing, so the start does not fail it.

## Layer boundary

| Concern | Runs in |
|---|---|
| HTTP routes, OpenAPI, the chat and events streams | `api` |
| Migrations and the default workspace, at startup | `api` |
| Upload streaming, dedup and enqueueing | `api` |
| Query embedding and `retrieve()` for chat | `api`, in process |
| Chat runs, the chat stream and thread titles | `api` |
| Admission to the local runtime, and text generation for every other process | `api` ([admission](local-models/admission.md)) |
| Model catalog, downloads and the hardware probe | `api` |
| Parse, chunk, embed and index a document | `worker-ingest` |
| Generate and render an artifact, index its body | `worker-studio` |
| Read a link added from the web, a page or a video's transcript, on the user's own connection | `worker-plugins` ([sources from the web](web-sources.md)) |
| Sidecar lifecycle, the keychain secret, updates, opening files natively | Electron main |

The rules that keep the processes out of each other's way:

- The API owns the schema. `upgrade_to_head()` runs in the API's lifespan before anything else, and the workers only read and write rows ([ADR 0005](../adr/0005-hand-written-migrations.md)). The API then seeds a workspace named "My Workspace" if none exists.
- A job is enqueued after the commit that writes its row. The worker is another process and would otherwise look for a row the request had not committed.
- Workers change status through [`worker/jobs.py`](../../surfsense_local/backend/worker/jobs.py): `begin_job` marks a row `processing` unless it was cancelled, `raise_if_cancelled` runs between steps, and `finish_job` writes the terminal status only if a cancel has not won the race. A running job is never killed; it notices a cancel at its next step.
- Every connection runs in WAL mode with a 5-second busy timeout, foreign keys on and sqlite-vec loaded, and opens transactions with `BEGIN IMMEDIATE`, so a read-then-write waits for the lock instead of failing. The price is that no transaction may stay open across a slow call. The API raises if a request opens one on the event loop, and `async` handlers run each stretch of session work through `transact()` ([`api/dependencies.py`](../../surfsense_local/backend/api/dependencies.py)).
- Ingest runs one job at a time because it saturates a CPU and writes to the file the API serves from. Studio mostly waits on a model, so it runs four. Separate queues keep an import from sitting in front of a summary ([ADR 0008](../adr/0008-two-job-queues.md)).

## Freshness

- Workers call `POST /internal/events` after each status change ([`worker/notify.py`](../../surfsense_local/backend/worker/notify.py)): ingest and the plugins worker send a `documents` event keyed by document id, the plugins worker for each step of a link's pull, and Studio an `artifacts` event keyed by artifact id. The notice is best-effort with a 2-second timeout; losing one costs a live update, never the job.
- The API announces each reply, chat or agent, starting, changing state and ending on the same stream, as a `chat-runs` event keyed by thread id with status `running`, `queued`, `needs-approval` or `done` ([chat](chat.md#runs)).
- The API notifies of its own document changes on the same stream, straight to the broker: a note written, an upload, a rename or edit, a retry, a cancel, and a delete, whose status is `deleted` ([`api/notify.py`](../../surfsense_local/backend/api/notify.py)). So a change reaches an open window whoever made it: the window itself, a plugin, or a second window.
- The API fans each notice out on `GET /workspaces/{id}/events` ([`modules/events/`](../../surfsense_local/backend/modules/events/)) as a named SSE event whose data is `{"ids": [...], "status": "..."}`, with a transient `progress` `{done_s, total_s}` on a recording's event for each transcribed window ([documents](documents.md#recordings)). The stream opens with a `: connected` comment and sends `: ping` after 15 idle seconds. The broker is an in-memory map, which holds because one uvicorn process serves the app.
- The frontend holds one subscription per workspace, shared by the lists that listen ([`features/workspaces/workspace-changes.ts`](../../surfsense_local/frontend/src/features/workspaces/workspace-changes.ts)), and closes it with the last of them. The sources panel reloads its list on each `documents` event and the Studio artifact list on each `artifacts` event; both reload each time a dropped stream is back, for what changed while nothing listened. Because a notice can be lost, each list also refetches every 10 seconds while any of its rows is `pending` or `processing`, and stops when none is: a lost notice leaves a row stale for at most that long, and nothing is requested on a timer while nothing is in flight.

## Data directory

```text
~/.surfsense/                 ~/.surfsense-dev under `pnpm dev`
├── surfsense.db              every table and the search index
├── huey.db                   the ingest, studio and plugins queues
├── usage-counts.json         hourly counts for usage statistics, pruned after 40 days, no content
├── job-packs/                the installed job packs, <id>/<version>/, checked on every read
├── models/                   GGUF weights and llama-server's models.ini
├── images/                   sd-server weights (hosts with sd-server staged)
├── electron/                 Electron's userData: secret.bin, updates.json, privacy.json, window and theme prefs
├── agent/                    opencode.json, which the API writes, and opencode's own home (hosts with opencode staged)
└── data/workspaces/<id>/
    ├── documents/<id>/       the upload, under its own name
    ├── chats/<id>/           images a thread's turns carried
    ├── artifacts/<id>/       an artifact's rendered file, named by role
    └── agent/                each agent thread's folder and the text its sources link to
```

- The bundled embedding, parser and voice models are read from `SURFSENSE_LOCAL_MODELS_DIR`: the app's resources when packaged, `backend/models` under `pnpm dev`, and `<data dir>/models` for a bare `uv run`.
- Paths under `data/` are built from row ids. The only part of a user's filename that reaches the disk is a validated extension.
- A bare `uv run` with no `SURFSENSE_LOCAL_SECRET` writes its key to `secret` beside the database.
- `SURFSENSE_LOCAL_DATA_DIR`, `SURFSENSE_LOCAL_HOST` and `SURFSENSE_LOCAL_PORT` override the defaults. Tables and files are detailed in [`data-model.md`](data-model.md).

## Frontend

- A Vite and React SPA with Tailwind and shadcn/ui components in `components/ui/`, built on Base UI in shadcn's `base-nova` style; assistant-ui drives the conversation, and still depends on Radix. Packaged, Electron loads `frontend/dist/index.html` from disk, which is why Vite builds with relative asset paths. In dev it loads the Vite server on port 5173. Each `@font-face` keeps only its sources up to its WOFF2 ([`woff2-only-fonts.ts`](../../surfsense_local/frontend/vite-plugins/woff2-only-fonts.ts)): Chromium requests the WOFF and TrueType copies KaTeX and IBM Plex Mono list after it only when the WOFF2 fails to load, so they stay out of the build.
- The API's address comes from the preload: Electron passes it as a command-line argument and [`preload/index.ts`](../../surfsense_local/electron/src/preload/index.ts) exposes it as `window.surfsense.apiUrl`. In a bare browser there is no preload, requests stay root-relative, and the Vite dev server forwards `/health`, `/llm`, `/workspaces`, `/chat` and `/artifacts` to `127.0.0.1:8000`.
- The preload bridge is the renderer's only other channel: opening or revealing an original file natively, opening an external link (an allowlisted one, one the user confirmed in the link popup, or a listed plugin's page by its id), the platform name, updates, theme, the title bar, this session's log, unexpected sidecar-exit notices, and the operating system's microphone switch for SurfSense. The renderer never sees Node or the sidecars directly. A source with a registered viewer (PDF first) is fetched from the API and previewed in place of the left sidebar; other file types keep the native open action ([`documents.md`](documents.md)).
- Electron approves every permission a session has no handler for, so the main process gives each session request and check handlers as it is created ([`permissions/`](../../surfsense_local/electron/src/main/permissions/)), before the app is ready. `media` is granted only to the main window's main frame on the app's own page, a file in the SPA's own folder when packaged and Vite's origin in development, and only for audio: a camera, a desktop or tab capture and `display-capture` are refused. Every other permission keeps Electron's own answer, so clipboard writes keep working; a strict allowlist would need an audit of every permission the app uses. The Word snapshot window's session refuses every permission ([agent](agent.md#previews)).
- `window.surfsense.microphone` answers the operating system's side ([`microphone/`](../../surfsense_local/electron/src/main/microphone/)), for the main window's main frame only: `status()` is `systemPreferences.getMediaAccessStatus("microphone")` on Windows and macOS, and `granted` on Linux, which has no switch for an AppImage or a deb; `request()` asks macOS with `askForMediaAccess` before the page calls `getUserMedia`, and on Windows reports the switch as it is; `openSettings()` opens `ms-settings:privacy-microphone` or the macOS Privacy › Microphone pane, which `allowedExternalUrl` cannot, since it passes only https, and answers false on Linux. The page never names the address.
- API calls go through `request()` in [`lib/api.ts`](../../surfsense_local/frontend/src/lib/api.ts), except the Studio viewers, which fetch an artifact's file bytes directly; an `<img>`, `<audio>` or download link takes its absolute address from `apiUrl()`. `request()` prefixes the address, turns an error body into an `ApiError` with its `code`, and when a user action is refused with `403 egress_disabled` it asks for consent and retries once.
- TanStack Query holds most server state: threads and messages, the citation panel, the model catalog and settings, the Studio formats and artifact list, and an open artifact with what its viewer reads. An `artifacts` event invalidates the list and every open artifact under one key prefix ([`features/studio/query-keys.ts`](../../surfsense_local/frontend/src/features/studio/query-keys.ts)), so a regenerated artifact that is open shows its new generation. The sources list is component state, reloaded on the events above.
- There is no router. [`app/app-bootstrap.tsx`](../../surfsense_local/frontend/src/app/app-bootstrap.tsx) asks `GET /llm/onboarding`, then renders either onboarding ([`local-models/selection.md`](local-models/selection.md)) or the lazily loaded dashboard: the workspace rail, threads and sources on the left, the conversation in the middle, and Studio, artifacts and the citation panel on the right. The left and right columns resize by dragging their inner edge, and the conversation keeps at least 520 px ([studio](studio.md#the-studio-panel)).
- While startup waits on the API, [`features/startup/`](../../surfsense_local/frontend/src/features/startup/) draws the dashboard's constant parts, with nothing to press: the columns at their saved widths, the "SurfSense" and "Studio" headings, and either a new chat's box or an open thread's message skeleton, as the last view was; a thread's composer arrives with its messages. The new chat's box takes typing but sends nothing, and the text goes to the dashboard's composer through a store `AppBootstrap` owns and provides to both (`startup-input`). The composer sets the text with `composer.setText`, then, once it shows, places the caret and tells the `@` trigger where it is through assistant-ui's trigger context (`resource.setCursorPosition`): the list tracks its own cursor, apart from the box's. Startup waits for an input method's composition to end first. One `@` rule (`mention-matcher.ts`) decides in both places whether the caret is in a mention, the composer's adding the names a search may match past a space. When new chats open in Agentic, which the dashboard stores for the next launch, `@` in the box shows a skeleton of the `@` list. The dashboard draws the same parts with the same components (`composer-surface.tsx`, `conversation-scroll.tsx`, `mention-list.tsx`, rendered around assistant-ui's parts with Base UI's `useRender`), and the box shares its shape with the composer's rich input (`composer-text-class.ts`), so nothing moves when it takes over; its contents fade in over 200 ms, or appear at once if the wait was under 150 ms or motion is reduced. The frame is drawn only when onboarding was last seen done on the same database, which Electron names by the database file's identity (`window.surfsense.databaseIdentity()`), so a database made since, a first launch and onboarding get the plain background. Docker has no bridge and always gets the plain background. A test walks the frame's imports with TypeScript's parser and keeps them off the chat runtime and every feature's `api.ts`, so it stays in the first chunk. No test measures the two frames' layout in a browser yet.
- Settings › General's Reduce motion is Match system, On or Off, kept in the page's `localStorage`, so the desktop and Docker behave alike. [`features/motion-preference/`](../../surfsense_local/frontend/src/features/motion-preference/) turns it and the OS setting into one `reduce-motion` class on the document root, and `index.html` sets the class before the first frame. `motion-reduce:` reads that class, script reads `motionIsReduced()`, and one rule in `index.css` stops every other transition and animation except spinners, skeletons and scroll fades. Off can't reach the OS-only rules that sonner and shadcn's shimmer ship, so with the OS asking to reduce motion, toasts and the shimmer stay still.
- Code is grouped by feature under `src/features/`. Each HTTP contract lives in one feature's `api.ts`, next to its hooks and components, and other features import it from there.

## Codemap

- [`backend/api/`](../../surfsense_local/backend/api/): `create_app()` and its lifespan (migrations, the default workspace, a background catalog warm-up), the per-request session and `transact()`.
- [`backend/modules/`](../../surfsense_local/backend/modules/): one folder per feature, holding whichever of its models, schemas, router and service it needs: `workspaces`, `documents`, `chunks`, `chat`, `artifacts` (Studio), `events`, `llm` (runtimes, catalog, connections, selection), `egress`, `agent`, `plugins`, `license`, `jobs` (job packs, their delivery and runs), `migration` (import) and `health`. `shared.db.import_models()` imports every model at startup, because relationships name their targets as strings.
- [`backend/worker/`](../../surfsense_local/backend/worker/): `consumer.py` drains one queue per process, `jobs.py` holds status transitions and cancellation, `notify.py` the change notice, and `ingestion/` and `studio/` the two pipelines.
- [`backend/shared/`](../../surfsense_local/backend/shared/): configuration, the engine and its pragmas, `upgrade_to_head()`, the three Huey queues, `retrieve()`, and the secret that encrypts stored keys.
- [`backend/alembic/`](../../surfsense_local/backend/alembic/): revisions `0001` to `0033`, all hand-written. `env.py` has no `target_metadata`, so autogenerate cannot run by accident.
- [`frontend/src/features/`](../../surfsense_local/frontend/src/features/): `chat`, `agent`, `sources`, `studio`, `workspaces`, `dashboard`, `models`, `onboarding`, `settings`, `egress`, `plugins`, `license`, `jobs`, `migration`, `updates` and `feedback`.
- [`electron/src/main/`](../../surfsense_local/electron/src/main/): `index.ts` (the window, IPC and the paths it hands to boot), `sidecars/` (boot, the supervisor, one spec per sidecar, and the image-model, preset, audio and agent watchers), `session-log/` (this run's output, for issue reports), `startup-failure/` (what the dialog says when the API does not start), `permissions/` (who may use the microphone), `microphone/` (the operating system's switch), `secret.ts`, `updater.ts` and `document-files.ts`.

## Where to read next

- [Data model](data-model.md): tables, the search index, revisions, files on disk.
- [Documents](documents.md): workspaces, upload, notes, the ingest pipeline.
- [Search](search.md): `retrieve()`.
- [Embedding model](embedding.md): the model that embeds the library, chosen once at onboarding.
- [Chat](chat.md): grounding, the stream, runs, citations.
- [Agent](agent.md): a thread opencode answers in steps, and how it is kept to loopback.
- [Sources from the web](web-sources.md): links searched through SearXNG or WebRouter, or pasted, read into sources on the user's own connection, with no license.
- [Plugins](plugins.md): MCP servers whose tools the agent calls; the [plugin host](plugin-host.md) runs SurfSense's own, and the [plugin registry](plugin-registry.md) lists third-party ones.
- [Backend](backend.md): the one process on SurfSense's servers: the plugin host and the [license portal](license/portal.md).
- [Model capabilities](model-capabilities.md): the measured level each chat model gets, and what follows from it.
- [Studio](studio.md): artifact formats, jobs, viewers.
- [Jobs](jobs.md): job packs, their delivery from the license server and their runs, starting with a security questionnaire filled in from the firm's own policies; the Jobs screen; and the eval harness that measures them.
- [Connections](connections.md): OpenAI-compatible endpoints and where keys live.
- [ChatGPT subscription](chatgpt-subscription.md): a connection signed in with a ChatGPT account, answered through the Responses API.
- [Claude plan](claude-plan.md): a connection to the user's own Claude Code, answering chat and running Agentic threads as a second engine.
- [Docker](docker.md): the desktop stack without Electron, as one container on a server.
- [Legacy stack](legacy.md): the self-hosted stack from before 2.0, on the `legacy` branch only, and what moved out of it.
- [Docker access](docker-access.md): who can open the Docker image, its password and setup, and sign-in turned off behind a proxy.
- Local models: [runtime](local-models/runtime.md), [fit](local-models/fit.md), [admission and parallel slots](local-models/admission.md), [catalog](local-models/catalog.md), [selection and onboarding](local-models/selection.md).
- [Localization](localization.md): the interface in ten languages.
- [Storage location](storage-location.md): moving the models or all data to another drive, on the desktop only.
- [Egress](egress.md), [Office pack](office-pack.md), [import](import.md), [license in the app](license/app.md), [license portal](license/portal.md), [updates](updates.md), [usage statistics](usage-statistics.md), [about](about.md), [guides](guides.md), [issue reports](issue-reports.md), [resource usage](resource-usage.md), [packaging](packaging.md), [install channels](install-channels.md).
- [Contracts](../contracts/README.md) between the trees.

## Known gaps

- The sources list reloads itself on a workspace event rather than through TanStack Query: it is component state, so nothing else that shows a document is invalidated by the same event.

