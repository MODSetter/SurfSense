# ADR 0096: Markdown documents are text the agent writes, not a Studio draft it starts

- **Status:** Accepted
- **Date:** 2026-12-05
- **Supersedes:** none. It applies [ADR 0066](0066-web-pages-are-html-the-model-writes-without-network.md)'s split for `html` to Studio's `summary` format, for the agent only
- **Source:** maintainer review of the Markdown save tool, 5 Dec 2026 (no permalink)

## Context

Studio's `summary` format, labelled Markdown, is drafted by Studio's model from the selected sources. The agent could start that draft with `surfsense_create_artifact`, but nothing told the model that `summary` meant Markdown. The draft also ignored what the agent had already read or written (the chat, web pages, an analysis) and could not be continued as a next version. A `.md` file the agent wrote itself stayed in `outputs/`, which the app shows nowhere. Web pages had the same problem until ADR 0066 had the agent write the page and keep it with `surfsense_save_page`.

## Decision

- The agent writes a Markdown document itself, as a `.md` file under `outputs/`, and keeps it with `surfsense_save_markdown` as a version of Studio's `summary` format. The file is stored as written, with no model asked, and its text is the indexed body.
- `surfsense_create_artifact` no longer offers `summary`. Asked for it, the tool refuses and names `surfsense_save_markdown` and the `surfsense-markdown` skill, as it does for `html`.
- Studio's own Markdown button keeps drafting from sources. Only the agent's route changes.
- Studio's Markdown viewer renders with the rules for untrusted text: no image loads and raw HTML is sanitized. The agent writes this text after reading web pages and sources that may carry instructions, and an image's address can carry what the agent read.

## Consequences

- The agent's Markdown is versioned, carries what it read from any source, and is edited in its chat like its other documents. Studio's Refine does not apply.
- An agent turn that wanted a quick Markdown summary of many sources now reads them itself instead of handing the selection to Studio's model.
- Markdown documents hold text only. Images, including ones Studio's own drafts might name, do not display; a document that needs pictures is a web page or a Word document.
