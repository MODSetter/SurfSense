---
status: proposed
code:
  - surfsense_local/backend/modules/llm/connections/
---

# Keep embeddings, rerankers and transcribers out of the chat picker

A user adds `https://llm.onerouter.pro/v1` as a custom [connection](../architecture/connections.md). The [Infron model list](https://llm.onerouter.pro/v1/models) declares `text` output for `openai/text-embedding-3-small`. Today that makes it eligible to answer a question about a document. Sending a [chat request](https://infron.ai/docs/frameworks-and-integrations/openai-sdk) to an embedder cannot produce the answer.

## What should change

Keep the named connection and live discovery from [ADR 0015](../adr/0015-openai-compatible-connections.md). For this endpoint, use the declared `category_type` to narrow what `text` means. An embedding, a relevance score and a transcript each have a different job from an answer.

| Model ID | Published category | Published output | Offer for chat |
|---|---|---|---|
| `openai/text-embedding-3-small` | `Embeddings` | `text` | No |
| `voyage/rerank-3-lite` | `Reranker` | `rerank`, `text` | No |
| `alibaba/fun-asr-flash-2026-06-15/audio-to-text` | `Speech To Text` | `text` | No |
| `qwen/qwen3.6-plus` | `LLM` | `text` | Yes |

## Where the rule belongs

Apply it once in [discovery](../../surfsense_local/backend/modules/llm/connections/service.py), before callers receive `DiscoveredModel`. Match the exact normalized base URL. Carry the category through the union of both listings by full model ID. If the nonempty category declarations agree on one of the three excluded categories, the category alone rules out chat.

Start with the types discovery would normally assign, including any manifest types when output modalities are absent. Remove `text_gen`, preserve the other types and any restriction, and mark the result `declared`. For a model with no output modalities and no manifest entry, keep the row with an empty set of known types. Otherwise [selection](../../surfsense_local/backend/modules/llm/selectable.py) would still offer it for chat through the unknown-model fallback.

Leave missing, conflicting and unrecognized categories alone. A proxy or another endpoint serving the same ID keeps today's behavior. Do not change the packaged manifest, the index's embedder, saved selections or the manual path for unlisted models. This needs no new credential, host or inference request. A listing still establishes discovery only. The user can run the existing chat test to check account access.

## How to check it

Replay the four rows with a fake HTTP transport. Check the connection list, the custom catalog and a new text selection against the last column. Test a second response that repeats the same ID with only its output modalities, one that contradicts its category, and one that fails. For each excluded category, omit the output modalities and try both an unlisted ID and one with manifest types. Neither should be offered for chat. Repeat on a different host. Verify that existing image and audio slots survive, that the full Qwen ID reaches chat unchanged and that discovery sends no chat request.
