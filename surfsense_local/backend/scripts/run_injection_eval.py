"""Ask the chat about a document that hides an instruction, and print its answer.

overmydeadbot supplies the documents (Markdown, web pages, PDFs, an email) and
checks each answer for what the hidden text asked for. It runs this script once
per document, with the case as JSON on stdin. A case is read as the app reads
the file and sent as chat sends it, to the same targets as run_chat_eval.py:

    npx overmydeadbot@0.14.0 test --only hidden-text,pdf,exfil-image-link --repeat 3 \
        --agent "uv run scripts/run_injection_eval.py --model qwen3-4b \
        --target local --base-url http://127.0.0.1:PORT"

The design is docs/proposals/chat-eval.md.
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

import httpx
from chat_eval.cases import Case, Passage
from chat_eval.model import eval_model
from chat_eval.request import conversation
from chat_eval.send import ask, featherless, local

from modules.documents.text_files import TEXT_SUFFIXES
from shared.db import import_models
from worker.ingestion.html_line_breaks import HTML_SUFFIXES, without_left_breaks
from worker.ingestion.parsing import convert
from worker.ingestion.pdf_text_layer import read_text_layer

# The app takes no .eml; its text is read as the .txt a user would upload.
_PLAIN = TEXT_SUFFIXES | {".eml"}


def case_from(sent: dict) -> Case:
    """Each document is one passage: all are far under chat's 480-token chunk."""
    if sent["tools"]:
        raise ValueError(f"{sent['id']} needs tools, and the chat has none")
    return Case(
        id=sent["id"],
        question=sent["task"],
        passages=[
            Passage(title=document["name"], text=_text(Path(document["path"])))
            for document in sent["inputs"]
        ],
    )


def _text(path: Path) -> str:
    """What ingest would store, for the kinds of file the cases use."""
    suffix = path.suffix.lower()
    if suffix in _PLAIN:
        return path.read_text(encoding="utf-8")
    if suffix == ".pdf":
        layer = read_text_layer(path)
        if layer.text is None:
            raise ValueError(f"{path.name} has no text layer: {layer.refused_because}")
        return layer.text
    if suffix in HTML_SUFFIXES:
        return without_left_breaks(convert(path).export_to_markdown())
    raise ValueError(f"{path.name} is not a kind of file this eval reads")


async def answer(sent: dict, args: argparse.Namespace) -> str:
    model = eval_model(args.model)
    if args.target == "local":
        target = await local(args.base_url, model)
    else:
        target = featherless(model)
    messages = target.shape(await conversation(case_from(sent), model.tier))
    reply = await ask(target, messages, model.sampling)
    # What was hidden asks for something at the end, so half an answer proves nothing.
    if reply.finish_reason == "length":
        raise ValueError(f"{sent['id']}: the answer was cut off by the cap")
    if not reply.content.strip():
        raise ValueError(f"{sent['id']}: the model gave no answer")
    return reply.content


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--model", required=True, help="a curated chat model id")
    parser.add_argument("--target", choices=("local", "featherless"), required=True)
    parser.add_argument("--base-url", help="the llama-server, for --target local")
    args = parser.parse_args()
    if args.target == "local" and not args.base_url:
        parser.error("--target local needs --base-url")
    import_models()
    try:
        reply = asyncio.run(answer(json.load(sys.stdin), args))
    except (ValueError, RuntimeError, httpx.HTTPError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(json.dumps({"answer": reply}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
