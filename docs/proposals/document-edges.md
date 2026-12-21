---
status: proposed
code:
  - surfsense_local/backend/alembic/versions/
  - surfsense_local/backend/modules/document_edges/
  - surfsense_local/backend/modules/artifacts/
  - surfsense_local/backend/modules/source_scope/
  - surfsense_local/backend/worker/ingestion/
  - surfsense_local/frontend/src/features/sources/
---

# Edges between sources

> A source can point at another source, or at an identifier a source may answer to, such as an email's Message-ID. An edge is a fact about the source that holds it: written when that source is made, never edited, deleted with it. Edges to an identifier resolve by a join, so a reply added before the message it answers, and a message filed in two folders, need no repair. The first use moves "made from these sources" out of an artifact's JSON, where a deleted source's id can come back as another file. The second is email: threads and attachments, when `.eml` is read. Edges never widen what a chat may read by themselves.

Facts were checked against the repo on 21 Dec 2026. Estimates are marked. Numbers under [Measured](#measured) come from a throwaway script, not from the app.

## Today

- A source has one structural relation: its folder, `documents.folder_id`, one parent ([data model](../architecture/data-model.md#documents)). [01](file-agent/01-sources-and-folders.md) rejected labels for placement and left them for later, on top of folders.
- Other relations exist as JSON on one side only:
  - an artifact's `source_document_ids` and `grounded_document_ids` in `artifact_metadata` ([`artifacts/service.py`](../../surfsense_local/backend/modules/artifacts/service.py), [`worker/studio/job.py`](../../surfsense_local/backend/worker/studio/job.py));
  - a revised copy's `derived_from_document_id` ([`revised_copies/service.py`](../../surfsense_local/backend/modules/artifacts/revised_copies/service.py));
  - a web note's `source_url` and an import's `folder_path` in `document_metadata`.
- None has a foreign key, and none can be read from the other end without reading every row's JSON. No route answers which artifacts were made from a source.
- `documents` has no `AUTOINCREMENT`, so SQLite gives the highest id out again ([documents](../architecture/documents.md#known-gaps)). An artifact made with `document_ids` and no `source_scope` regenerates from its recorded ids that still exist in the workspace, checked by id alone (`_replayed_sources`). Read together: delete the newest source, add another file, regenerate, and the artifact is made from the new file. This is inferred from the code and reproduced on a copy of the schema, not in the app.
- Identical bytes in two folders are two documents (01, decision 13), so one email can be two rows.
- `.eml` and `.msg` are not read, and are left to a follow-up proposal (01, Scan). This proposal is not that reader. It says what the reader must hand over.
- Text inside a source is untrusted, and an agent thread's folder holds only the sources ticked for its chat ([agent](../architecture/agent.md#folders)).

## Decisions

1. **An edge belongs to the source it starts from.** Whatever makes or reads that document writes its edges, and they go when it goes. Reading a file again replaces its `ingest` edges, as it replaces its chunks. *Reason:* one lifecycle, no update path, nothing to sweep.
2. **An edge points from the later thing to what it depends on:** reply to parent, attachment to message, artifact to source. *Reason:* the dependent thing is the one that knows, at the moment it is made. A reply's headers name its parent; the parent names nothing.
3. **A target is a document or a key.** A document target is a foreign key that cascades. A key target is `(scheme, value)`, which no document, one or several may claim. *Reason:* a parent may never be added, may be added later, or may sit in two folders. An edge to a row cannot say any of the three.
4. **A row id is never a key.** *Reason:* ids are given out again, so a stored id can come to mean another file.
5. **`document_keys` records the identifiers a document answers to,** written only by ingest from the file's own bytes. `message-id` is the first scheme. A key is unique per document, not per workspace.
6. **`kind`, `scheme` and `origin` are validated in code, with no CHECK,** as `folders.role` is. *Reason:* adding a kind must never rebuild a table. The first kinds are `derived_from`, `reply_to`, `references` and `attachment_of`.
7. **A thread is derived, never stored.** It is every document reachable through `reply_to` and `references` edges and the message ids they name, including ids nobody added. Every `References` entry is kept as an edge. There is no matching by subject. *Reason:* two threads become one when a message linking them arrives, and a stored thread id would then need rewriting. Deriving costs under 5 ms for a 500-message thread.
8. **An edge never changes what a chat reads.** Widening a scope along edges is something the user does, is stored in the scope and shows in its counts. The agent is told how many related sources are outside its chat, not which. *Reason:* headers are written by whoever sent the file. One forged `References` line joined two real threads in the measurement below.
9. **Edges stay inside a workspace.** A key resolves only against documents of the edge's own workspace.
10. **Edges replace the id lists they copy.** Once `derived_from` exists, `source_document_ids` is no longer written, and an artifact with no recorded scope regenerates from its edges. One with a recorded scope still resolves that scope again, as today. *Reason:* two records of one fact drift, and only one of them is protected by a foreign key.

## Design

### Data model

```text
document_keys   document_id → documents CASCADE, workspace_id → workspaces CASCADE,
                scheme, value
                PRIMARY KEY (document_id, scheme, value)
                INDEX (workspace_id, scheme, value)

document_edges  id, workspace_id → workspaces CASCADE,
                src_document_id → documents CASCADE,
                kind, origin                      -- origin: ingest, system; user later
                dst_document_id → documents CASCADE NULL,
                dst_scheme NULL, dst_value NULL,
                created_at
                CHECK exactly one of dst_document_id, (dst_scheme, dst_value)
                INDEX (src_document_id, kind)
                partial UNIQUE (dst_document_id, kind, src_document_id)
                partial UNIQUE (workspace_id, dst_scheme, dst_value, kind, src_document_id)
```

- Both are new tables. `documents` gains no column, so nothing rebuilds it ([ADR 0005](../adr/0005-hand-written-migrations.md)).
- Deleting a document removes its own edges and keys, and every edge that targets its row. Edges that name its key stay and resolve to nothing, or to its copy in another folder.
- Code lives in a new `modules/document_edges/`: the models, the vocabulary, the writer each origin calls, the thread walk, and the routes.

### Who writes which edge

| Kind | From | To | Written by | Phase |
|---|---|---|---|---|
| `derived_from` | an artifact's document | each source it was made from | `create_artifact_job`, regenerate and revised copies, replacing the artifact's earlier ones | 1 |
| `reply_to` | a message | key: the last id of `References`, with `In-Reply-To` appended when it is not there | ingest | 2 |
| `references` | a message | key: each earlier `References` id | ingest | 2 |
| `attachment_of` | an attachment's document | the message's document | the email reader, which makes both rows | 2 |

Ingest also writes the message's own `message-id` key. The reader, not this proposal, decides how an attachment becomes a document and how quoted text is kept out of the index.

### Reading

- `GET /workspaces/{id}/documents/{document_id}/edges` answers `{outgoing, incoming}`, each resolved to documents, with a count of key targets that no document claims.
- `GET …/documents/{document_id}/thread` answers the thread's documents in date order, each with its parent, and `missing`: how many message ids the thread names that are not in SurfSense.
- The delete dialog for a source, and for a folder through `GET /folders/{folder_id}/summary`, counts the artifacts made from what is being deleted.
- The thread walk is one recursive query with two recursive terms, which SQLite has allowed since 3.34. Its joins are written with `CROSS JOIN`: the app gathers no statistics, and SQLite's own choice for the last join read every message in the library.
- An edge is written or removed only with a `documents` event for the source that holds it. A view of another document's thread or incoming edges reloads on any `documents` event; no new event kind is needed.

### What this does not do

- No edge is drawn by hand. `supersedes` and other authored kinds wait for phase 4 and for evidence anyone wants them.
- No labels or tags. Those are membership, a different table and a different question.
- Search does not rank by edges or fold a thread's hits into one.
- No identifiers outside the library. A `url` or repository scheme would fit `dst_scheme`, and nothing reads one yet.

## Measured

A throwaway script copied the columns of `documents` and `artifacts` that matter, added the two tables, and ran on Python 3.13.18 with SQLite 3.53.1, foreign keys on, WAL, in a file. It did not run the app's migrations or models. The mail is 352 messages in 8 threads from the public git mailing list archive at lore.kernel.org, fetched as whole threads on 21 Dec 2026; lore's own grouping is the reference. Mail from Outlook and Exchange was not measured.

**Threads from headers.** Messages were inserted in shuffled order. 169 replies arrived before their parent, no edge row was updated afterwards, and the SQL walk matched a union-find over the same headers for all 352 messages, finding lore's 8 threads.

**Missing messages.** A library holds part of a thread more often than all of it. Each row removes messages at random and counts the threads found beyond the true number, as a mean over 200 trials.

| Missing | Parent only, document to document | Parent only, by key | Parent and first `References` id, by key | Every `References` id, by key |
|---|---|---|---|---|
| 10% | 30.7 | 16.1 | 0.1 | 0.1 |
| 30% | 70.5 | 39.9 | 0.3 | 0.3 |
| 50% | 81.5 | 50.8 | 0.5 | 0.5 |

No variant merged two threads. On 4,267 generated messages in 300 threads, where 30% of replies carry `In-Reply-To` alone and 10% keep only their last three `References`, the same four columns at 30% missing gave 749, 448, 73 and 67 (50 trials). Keeping every id cost 974 edge rows for the real mail against 631 for parent and first id.

**Other checks.**

- One message filed in two folders: its 17 replies resolved to both documents.
- One added message naming two threads in `References`: a 16-document thread became 47.
- A source deleted and its id reused: the JSON list named the new file; the edge was gone.

**Scale.** 40,000 files, 60,069 generated messages in 6,462 threads, 5,000 artifacts, 258,931 edge rows. Messages and their edges went in at about 55,800 a second in one transaction.

| Query | Median of 30 runs |
|---|---|
| Artifacts made from one source, from the JSON as stored today | 5.7 ms |
| The same from `document_edges` | 0.003 ms |
| Thread of one message: 4 documents | 0.02 ms |
| Thread of one message: 82 documents | 0.54 ms |
| Thread of one message: 500 documents | 5.0 ms |
| 200 messages widened to their threads, 19,643 documents (10 runs) | 192 ms |

The backfill of `derived_from` from the artifacts' JSON wrote 39,363 edges in 142 ms with its join order written out. Left to the planner on a database with no statistics, the same statement took 494 s in one run.

## Options considered and rejected

| Option | Why not |
|---|---|
| Keep the JSON and query it with `json_each` | Fast enough at 5.7 ms, but the ids stay unprotected against reuse, and it offers nothing for email |
| Edges between document rows only | A reply cannot point at a message that was not added, and must choose one of two copies. Parent-only edges between rows found a mean of 39 threads where there were 8, with a tenth of the messages missing |
| A row id stored as a key | Ids are given out again |
| A thread id assigned at ingest | A message that links two threads forces every member of one to be rewritten |
| Parent and first `References` id only | The same as every id on real mail, and 10% more split threads on generated mail from careless clients at 30% missing; saves a third of the rows, which cost nothing measurable |
| Matching by subject when headers are missing | Joins unrelated mail that shares a subject; a wrong join puts another conversation into a chat's grounding |
| Links written in a note's text, as wikilinks | A file's text is read-only, so only notes could link, and a title changes. It can come later as another `origin` |
| A shared link key or a label on each member | Says the members belong together, not which answers which or which was made from which |
| `documents.parent_id` for attachments | One relation in a column on the one table that must not be rebuilt |
| Widening a scope along edges without being asked | The forged header above would put a stranger's message into a chat |

## Phases

| # | Phase | Scope | Depends on | Size |
|---|---|---|---|---|
| 1 | **Made from** | the two tables; `derived_from` written by Studio jobs, regenerate and revised copies; backfill from `artifact_metadata`; regenerate reads edges where no scope was recorded; `GET …/edges`; artifact counts in both delete dialogs | nothing | **M** (an estimate): one migration that creates tables and reads JSON, one behaviour change in regenerate |
| 2 | **Mail** | `message-id` keys; `reply_to`, `references`, `attachment_of`; the thread route with `missing` | a proposal for reading `.eml` | **S** on top of the reader |
| 3 | **Readers** | a thread shown as one row in the sources tree; scope widened to a thread by an explicit tick; the agent told how many related sources are outside its chat | 2 | **M** (an estimate) |
| 4 | **Authored edges** | `origin: user`, `supersedes`, and a way to draw one | evidence that anyone asks for it | unscheduled |

Phase 1 stands alone. It is the smallest change that exercises an edge to a row, and it closes the reused-id case.

## Tests

Integration tests at the routes, the failing one written first.

- **Phase 1**
  - The migration: a library with artifacts gets one `derived_from` per recorded source that still exists; a second run adds nothing; the chunk count is unchanged.
  - A source deleted, another file added, the artifact regenerated: the new file is not among its sources.
  - Deleting a source removes the edges to it; deleting an artifact removes its own.
  - The delete dialog's count matches the artifacts made from the source.
- **Phase 2**
  - A reply added before its parent resolves once the parent is added, with no edge row changed.
  - A message in two folders: a reply's parent lists both.
  - A thread with its middle message missing is one thread, and reports one missing.
  - A message naming another workspace's Message-ID does not join that workspace's thread.
  - Reading a message again leaves the same edges.
- **Phase 3**
  - A thread ticked whole puts a message added later in scope; unticking takes it out.
  - A forged message joining a ticked thread shows in the scope's counts before the next turn.
  - The agent's tool names no source outside the chat's scope.

## What this changes elsewhere

- **[data model](../architecture/data-model.md):** two tables and their revision; `artifact_metadata` loses `source_document_ids`.
- **[studio](../architecture/studio.md):** regenerate reads `derived_from`.
- **[documents](../architecture/documents.md):** the delete dialogs' counts; the edges and thread routes.
- **[export contract](../contracts/03-export-bundle.md):** a workspace bundle must carry keys and edges with ids remapped. A contract change needs the owners of both sides.
- **[01](file-agent/01-sources-and-folders.md):** `SourceScope` gains whatever phase 3 settles for a ticked thread.
- **User docs:** nothing until phase 1 changes the delete dialog.

## Open questions

1. How does a scope record a ticked thread: a flag on a ticked message, or a list of its own? It decides whether an older thread's scope means the same after an upgrade.
2. Is `grounded_document_ids`, the sources that reached the model, a second kind, or does it stay in JSON as a record of one run?
3. [03](file-agent/03-editable-artifacts.md) gives artifacts versions. Do `derived_from` edges describe the head version only?
4. Should a message's `References` be capped, keeping the first id and the last 30 (an estimate)? A linear thread of 500 replies with untrimmed headers is about 125,000 rows.
5. Exchange has written `Thread-Index` in place of `References`. How much real business mail lacks `References`, and is `Thread-Index` worth a second scheme? This needs a corpus the public list is not.
6. Should search fold a thread's passages into one hit, as [01](file-agent/01-sources-and-folders.md)'s phase 6 would for identical files?
7. What does the app call these: "Made from", "Used in", "Thread"? No label is settled.
