import html
import json
from datetime import datetime
from urllib.parse import quote

from markdown_it import MarkdownIt

from modules.artifacts.models import Artifact, ArtifactFileRole
from modules.artifacts.sharing.models import ArtifactShare
from shared.config import get_storage_settings

# A structured study file is small by construction (20 cards, 10 questions).
# Anything larger is not parsed into the page, so a corrupt row cannot make a
# public request read an unbounded file into memory.
MAX_STRUCTURED_BYTES = 1_000_000

_MARKDOWN = MarkdownIt("commonmark", {"html": False})
_ESCAPE = html.escape

_FORMAT_LABEL = {
    "summary": "Markdown",
    "docx": "Word",
    "pptx": "Slides",
    "xlsx": "Spreadsheet",
    "html": "Web page",
    "pdf": "PDF",
    "mindmap": "Mind map",
    "flashcards": "Flashcards",
    "quiz": "Quiz",
    "podcast": "Podcast",
    "image": "Image",
    "infographic": "Infographic",
    "comic": "Comic",
}

_INLINE = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/webp",
    "image/gif",
    "image/avif",
    "audio/mpeg",
    "audio/wav",
    "audio/ogg",
    "audio/mp4",
    "video/mp4",
    "video/webm",
}

_EXTENSION = {
    "application/pdf": ".pdf",
    "application/json": ".json",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/avif": ".avif",
    "audio/mpeg": ".mp3",
    "audio/wav": ".wav",
    "audio/ogg": ".ogg",
    "audio/mp4": ".m4a",
    "video/mp4": ".mp4",
    "video/webm": ".webm",
    "text/html": ".html",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": ".docx",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": ".pptx",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ".xlsx",
    "application/vnd.ms-excel.sheet.macroEnabled.12": ".xlsm",
}

PAGE_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    # No script, no external asset, and no form: the page only reads the
    # artifact's own bytes. Inline style is the page's own stylesheet.
    "Content-Security-Policy": (
        "default-src 'none'; img-src 'self'; media-src 'self'; "
        "frame-src 'self'; style-src 'unsafe-inline'; base-uri 'none'; "
        "form-action 'none'"
    ),
}


def inline_mime(mime_type: str) -> bool:
    return mime_type in _INLINE


def download_filename(title: str, mime_type: str) -> str:
    from pathvalidate import sanitize_filename

    stem = sanitize_filename(title, platform="universal").lstrip(".") or "artifact"
    return f"{stem}{_EXTENSION.get(mime_type, '')}"


def render_notebook_page(artifact: Artifact, share: ArtifactShare) -> str:
    title = artifact.document.title
    body = _body(artifact, share.token)
    return _page(
        title=title,
        subtitle=(
            f"{_ESCAPE(_FORMAT_LABEL.get(artifact.format, artifact.format))}"
            f" &middot; shared {_date(share.created_at)}"
        ),
        body=body,
    )


def render_not_found_page() -> str:
    return _page(
        title="Not found",
        subtitle="",
        body=(
            "<p class='notice'>This link is not available. It may have been "
            "stopped or replaced.</p>"
        ),
    )


def _body(artifact: Artifact, token: str) -> str:
    primary = _primary(artifact)
    content = artifact.document.content or ""
    fmt = artifact.format

    if fmt in ("image", "infographic") and primary is not None:
        parts = [_image(artifact, token, primary)]
        if content.strip():
            parts.append(_markdown(artifact, content))
        return "".join(parts)
    if fmt in ("pdf", "comic") and primary is not None:
        return _pdf(artifact, token, primary)
    if fmt == "podcast" and primary is not None:
        parts = [_audio(token, primary)]
        if content.strip():
            parts.append(_markdown(artifact, content))
        return "".join(parts)
    if fmt == "flashcards" and primary is not None:
        rendered = _flashcards(artifact, primary)
        if rendered is not None:
            return rendered
    if fmt == "quiz" and primary is not None:
        rendered = _quiz(artifact, primary)
        if rendered is not None:
            return rendered

    parts = []
    if content.strip():
        parts.append(_markdown(artifact, content))
    if primary is not None:
        parts.append(_download(artifact, token, primary))
    return "".join(parts) or "<p class='notice'>This artifact has no content.</p>"


def _markdown(artifact: Artifact, content: str) -> str:
    """The page already prints the title, so a body that opens with the same H1
    does not print it twice."""
    lines = content.splitlines()
    if (
        lines
        and lines[0].startswith("# ")
        and lines[0][2:].strip() == artifact.document.title.strip()
    ):
        content = "\n".join(lines[1:]).lstrip("\n")
    return _MARKDOWN.render(content)


def _primary(artifact: Artifact):
    return next(
        (file for file in artifact.files if file.role is ArtifactFileRole.PRIMARY),
        None,
    )


def _file_url(token: str, role: ArtifactFileRole) -> str:
    return f"/public/notebooks/{quote(token, safe='')}/files/{role.value}"


def _image(artifact: Artifact, token: str, file) -> str:
    title = _ESCAPE(artifact.document.title)
    return (
        "<figure class='media'>"
        f"<img src='{_file_url(token, file.role)}' alt='{title}'>"
        "</figure>"
    )


def _pdf(artifact: Artifact, token: str, file) -> str:
    title = _ESCAPE(artifact.document.title)
    url = _file_url(token, file.role)
    return (
        f"<iframe class='pdf' src='{url}' title='{title}' loading='lazy'></iframe>"
        f"<p class='actions'><a href='{url}?download=1'>Download {title}</a></p>"
    )


def _audio(token: str, file) -> str:
    url = _file_url(token, file.role)
    return (
        f"<audio controls preload='metadata' src='{url}'></audio>"
        f"<p class='actions'><a href='{url}?download=1'>Download audio</a></p>"
    )


def _download(artifact: Artifact, token: str, file) -> str:
    title = _ESCAPE(artifact.document.title)
    url = _file_url(token, file.role)
    return f"<p class='actions'><a href='{url}?download=1'>Download {title}</a></p>"


def _flashcards(artifact: Artifact, file) -> str | None:
    deck = _json_file(artifact, file)
    cards = deck.get("cards") if isinstance(deck, dict) else None
    if not isinstance(cards, list):
        return None
    items = []
    for card in cards:
        if not isinstance(card, dict):
            continue
        front = card.get("front_text")
        back = card.get("back_text")
        if isinstance(front, str) and isinstance(back, str):
            items.append(
                "<li><p class='front'>"
                f"{_ESCAPE(front)}</p><p class='back'>{_ESCAPE(back)}</p></li>"
            )
    if not items:
        return None
    return f"<ol class='cards'>{''.join(items)}</ol>"


def _quiz(artifact: Artifact, file) -> str | None:
    quiz = _json_file(artifact, file)
    questions = quiz.get("questions") if isinstance(quiz, dict) else None
    if not isinstance(questions, list):
        return None
    items = []
    for question in questions:
        if not isinstance(question, dict):
            continue
        text = question.get("question_text")
        options = question.get("options")
        if not isinstance(text, str) or not isinstance(options, list):
            continue
        correct = question.get("correct_option_index")
        rendered = []
        for index, option in enumerate(options):
            if not isinstance(option, str):
                continue
            mark = " class='correct'" if index == correct else ""
            rendered.append(f"<li{mark}>{_ESCAPE(option)}</li>")
        explanation = question.get("explanation_text")
        why = (
            f"<p class='why'>{_ESCAPE(explanation)}</p>"
            if isinstance(explanation, str) and explanation
            else ""
        )
        items.append(
            f"<li><p class='question'>{_ESCAPE(text)}</p>"
            f"<ol type='A'>{''.join(rendered)}</ol>{why}</li>"
        )
    if not items:
        return None
    return f"<ol class='quiz'>{''.join(items)}</ol>"


def _json_file(artifact: Artifact, file) -> object | None:
    path = get_storage_settings().data_dir / file.storage_key
    try:
        with path.open() as handle:
            raw = handle.read(MAX_STRUCTURED_BYTES + 1)
        if len(raw) > MAX_STRUCTURED_BYTES:
            return None
        return json.loads(raw)
    except (OSError, ValueError):
        return None


def _date(value: datetime) -> str:
    return value.strftime("%d %b %Y")


def _page(title: str, subtitle: str, body: str) -> str:
    safe_title = _ESCAPE(title)
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>{safe_title}</title>
<style>
:root {{ color-scheme: light dark; }}
* {{ box-sizing: border-box; }}
body {{
  margin: 0;
  padding: 3rem 1.25rem 4rem;
  font: 16px/1.65 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  color: #1d1d1f;
  background: #fbfbfd;
}}
main {{ max-width: 48rem; margin: 0 auto; }}
.eyebrow {{
  margin: 0 0 .4rem;
  font-size: .75rem;
  font-weight: 600;
  letter-spacing: .08em;
  text-transform: uppercase;
  color: #6e6e73;
}}
h1 {{ margin: 0 0 .35rem; font-size: 2rem; line-height: 1.2; letter-spacing: -.02em; }}
.meta {{ margin: 0 0 2rem; color: #6e6e73; font-size: .9rem; }}
h1 + .meta:empty {{ margin: 0; }}
h2 {{ margin: 2rem 0 .6rem; font-size: 1.35rem; }}
h3 {{ margin: 1.6rem 0 .5rem; font-size: 1.1rem; }}
p, ul, ol, pre, table, blockquote {{ margin: 0 0 1rem; }}
pre {{
  padding: 1rem;
  overflow-x: auto;
  border-radius: .6rem;
  background: #f1f1f4;
  font-size: .85rem;
}}
code {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: .9em; }}
pre code {{ font-size: inherit; }}
blockquote {{ padding-left: 1rem; border-left: 3px solid #d2d2d7; color: #6e6e73; }}
table {{ border-collapse: collapse; width: 100%; font-size: .92rem; }}
th, td {{ padding: .5rem .6rem; border-bottom: 1px solid #e5e5ea; text-align: left; }}
a {{ color: #0066cc; }}
.media {{ margin: 0 0 1.5rem; }}
.media img {{ display: block; max-width: 100%; height: auto; border-radius: .6rem; }}
.pdf {{ width: 100%; height: 75vh; border: 1px solid #e5e5ea; border-radius: .6rem; background: #fff; }}
audio {{ width: 100%; }}
.actions {{ margin-top: 1rem; font-size: .9rem; }}
.cards, .quiz {{ padding-left: 1.4rem; }}
.cards li, .quiz li {{ margin-bottom: 1.2rem; }}
.front {{ margin: 0; font-weight: 600; }}
.back {{ margin: .3rem 0 0; color: #3a3a3c; }}
.question {{ margin: 0 0 .4rem; font-weight: 600; }}
.correct {{ font-weight: 600; }}
.correct::after {{ content: "  \\2713"; color: #1a7f37; }}
.why {{ margin: .4rem 0 0; color: #6e6e73; font-size: .9rem; }}
.notice {{ padding: 1rem 1.2rem; border-radius: .6rem; background: #f1f1f4; }}
footer {{
  max-width: 48rem;
  margin: 3rem auto 0;
  padding-top: 1rem;
  border-top: 1px solid #e5e5ea;
  color: #6e6e73;
  font-size: .8rem;
}}
@media (prefers-color-scheme: dark) {{
  body {{ color: #f5f5f7; background: #111113; }}
  .eyebrow, .meta, .back, .why, footer {{ color: #a1a1a6; }}
  pre, .notice {{ background: #1c1c1f; }}
  blockquote, th, td, .pdf, footer {{ border-color: #2c2c2e; }}
  .pdf {{ background: #1c1c1f; }}
  a {{ color: #4da3ff; }}
}}
</style>
</head>
<body>
<main>
<p class="eyebrow">Shared from SurfSense</p>
<h1>{safe_title}</h1>
<p class="meta">{subtitle}</p>
{body}
</main>
<footer>This is a read-only copy. Anyone with this link can view it.</footer>
</body>
</html>
"""
