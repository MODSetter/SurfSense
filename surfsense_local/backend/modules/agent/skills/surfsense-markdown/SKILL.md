---
name: surfsense-markdown
description: Make or change a Markdown document from the user's sources - notes, a summary, a brief, a README, a study guide, meeting minutes - by writing a .md file and keeping it in Studio with surfsense_save_markdown. Load it whenever the user asks for Markdown, a .md file, plain-text notes to keep, or a change to a Markdown document you made. Not for Word, PDF, slides or a spreadsheet (surfsense-documents), nor a web page (surfsense-html).
---

# Markdown documents

You write the document yourself, as one `.md` file under `outputs/`, and keep it with `surfsense_save_markdown`. SurfSense stores it as a version in Studio's Markdown format, where the user reads and downloads it. To change it later you edit the same file and save again, which makes the next version.

## How to make one

1. Read the sources and decide what the reader most needs.
2. Write `outputs/<short-name>.md` with your own file tools. Start with one `# ` heading, the document's title.
3. Save it with `surfsense_save_markdown`, giving `path` and `title`, and read the opening text it returns.
4. Tell the user in one line that it is in Studio.

## The contract

- UTF-8 text, GitHub-flavoured Markdown: headings, lists, tables, fenced code, links, block quotes.
- No images and no raw HTML: Studio shows the text only. For pictures, make a web page or a Word document instead.
- At most 1 MB. Split anything longer into several documents.
- Only what the sources and the user support. Every figure, date and name is one you found or were given. Cite a source by its file name when the user will want to check it.

## Saving

`surfsense_save_markdown` waits up to a minute for the document to be ready, then returns `Rendered artifact <id>, version <n>: <title>`, its opening text, and its working file. If Studio is still busy it returns `Queued artifact …` instead: tell the user it will appear in Studio when ready, and do not save it again.

## Editing one you made

- Edit the working file the save named, changing only what the user asked, then save it with `artifact_id`. Make every change asked for in that save, and say what you assumed.
- Keep the same `path` and `title`. A save without `artifact_id` under a title this chat already used is refused, naming the id to pass.
- If the working file is gone, write the document again in full and save it with `artifact_id`.
- A Markdown document Studio drafted cannot take a version here: save a new document instead.

## When a save is refused or fails

A refusal names the fix: a path outside `outputs/`, a file that is not `.md`, too large, not UTF-8, empty. Fix it and save again. If this is your third failed save for this request, stop and tell the user what failed.
