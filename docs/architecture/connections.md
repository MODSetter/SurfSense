# OpenAI-compatible connections

> **Partly built.** Classification from the remote manifest and the form's providers have shipped, and this page describes them. The [model catalog proposal](../proposals/model-catalog.md) still moves the model lists the cards and pickers read onto the remote catalog routes, and connections into a settings panel; connection storage, keys and the runtime stay.

A connection is one named remote endpoint that speaks the OpenAI API: a hosted provider, an organization's gateway, a vLLM server, or a local server such as Ollama or LM Studio. [ElevenLabs](#elevenlabs) and [Gradium](#gradium) are the exceptions, each with an API of its own. The user adds as many as they need, each with its own URL and optional key, and assigns a model from any of them to a model type, such as `text_gen` for chat or `image_gen` for images. SurfSense configures and selects endpoints; it does not load-balance them, and it never copies an endpoint's model list into the database. The keys are encrypted with a per-install secret that Electron keeps in the OS keychain.

**Code:** [`modules/llm/connections/`](../../surfsense_local/backend/modules/llm/connections/), [`modules/llm/providers/openai_compatible/`](../../surfsense_local/backend/modules/llm/providers/openai_compatible/), [`modules/llm/resolution.py`](../../surfsense_local/backend/modules/llm/resolution.py), [`modules/llm/selection.py`](../../surfsense_local/backend/modules/llm/selection.py), [`shared/secrets.py`](../../surfsense_local/backend/shared/secrets.py), [`electron/src/main/secret.ts`](../../surfsense_local/electron/src/main/secret.ts), [`frontend/src/features/models/remote/`](../../surfsense_local/frontend/src/features/models/remote/)
**Decisions:** [ADR 0015](../adr/0015-openai-compatible-connections.md), [ADR 0017](../adr/0017-egress-off-by-default.md), [ADR 0018](../adr/0018-keychain-envelope-encryption.md), [ADR 0049](../adr/0049-prompts-grow-at-the-end.md), [ADR 0084](../adr/0084-elevenlabs-is-a-connection-with-its-own-client.md)

## Terms

```text
provider             a protocol implementation: llamacpp, sdcpp, audiocpp or openai_compatible
provider connection  one named remote endpoint and its optional key
model                an id the endpoint lists live, or one entered by hand
model type           what a model is for, and the slot one selection fills: text_gen, image_gen, image_edit, video_gen, audio_gen or speech_to_text, which only a model on this computer fills
```

A connection is type-neutral: which slot it fills depends on the model assigned from it and the routes the endpoint implements. One gateway can hold several slots; chat and image models on separate infrastructure are two connections. "OpenAI-compatible" means compatible for a given route, not that every route exists. Core vLLM serves `/chat/completions` but no image output, while vLLM-Omni serves `/images/generations`, so a typical organization has one connection for each.

```text
OpenAI-compatible connection
  ├── GET  /models                  live discovery and health
  ├── POST /chat/completions        the text_gen selection
  ├── POST /responses               the text_gen selection, for a model recorded as served only there
  └── POST /images/generations      the image_gen selection
      └── POST /images              an alternate image route
```

Out of scope: a standalone OpenRouter provider or its legacy Chat Completions image contract; replica management, load balancing, failover and retries across connections; storing an endpoint's model list, pricing or billing, or syncing any of it in the background; embeddings through a connection; custom headers, mTLS, private CAs and other non-OpenAI transports. ElevenLabs and Gradium are the exceptions, [below](#elevenlabs).

## Data model

`provider_connections`:

| Column | Contract |
|---|---|
| `id` | the connection's identity; selections point at it |
| `label` | required, unique case-insensitively |
| `provider` | `openai_compatible`, enforced by a CHECK |
| `catalog_provider` | the remote manifest provider this reaches, such as `openai` or `neon`, or `custom` for an endpoint the manifest does not list; stored as chosen, never read from the URL |
| `base_url` | the exact API root, normally ending in `/v1`, stored without a trailing slash |
| `api_key_ciphertext` | the Fernet-encrypted key, nullable, never returned by any route |
| `auth_kind` | `api_key`, `chatgpt` for a connection signed in with a ChatGPT account, `claude_plan` for one run through the user's own Claude Code ([Claude plan](claude-plan.md)), `elevenlabs` for [ElevenLabs' own API](#elevenlabs), or `gradium` for [Gradium's](#gradium), enforced by a CHECK; added in place by `0023`, so existing rows read `api_key`, and widened by `0031`, `0035` and `0039` |
| `oauth_ciphertext`, `token_version` | a `chatgpt` row's encrypted token set and its refresh counter ([`chatgpt-subscription.md`](chatgpt-subscription.md)) |
| `created_at`, `updated_at` | |

A base URL must be `http` or `https` with a host, and may not carry credentials, a query or a fragment. Private, loopback and link-local hosts are valid: the API binds to loopback, and reaching internal endpoints is the point. If the API ever binds externally, this becomes an SSRF boundary and has to be redesigned first.

`selected_models` holds one row per model type. An `openai_compatible` row names its `connection_id`, and the foreign key cascades, so deleting a connection clears exactly the selections that used it. Two endpoints serving the same model id stay distinct, because a selection's identity includes the connection. The full table is in [`data-model.md`](data-model.md); choosing a model and onboarding are in [`local-models/selection.md`](local-models/selection.md).

## HTTP

| Method | Path | Does |
|---|---|---|
| `GET` | `/llm/connections` | list, by label, with `has_api_key` and never the key, and `serves`, the slots each can fill |
| `POST` | `/llm/connections` | create; `201` |
| `PUT` | `/llm/connections/{connection_id}` | replace |
| `DELETE` | `/llm/connections/{connection_id}` | delete it and the selections that use it, and leave every job checker that names it naming none ([jobs](jobs.md#runs)); `204` |
| `GET` | `/llm/connections/{connection_id}/models` | the endpoint's live model list |
| `POST` | `/llm/connections/{connection_id}/chat-test` | one short answer from a chosen model |
| `POST` | `/llm/connections/{connection_id}/image-test` | one image from a chosen model |
| `POST` | `/llm/connections/{connection_id}/speech-test` | one spoken line from a chosen model |

A ChatGPT connection is created by signing in, not by this write body, and its own routes are in [`chatgpt-subscription.md`](chatgpt-subscription.md#signing-in).

The write body:

```json
{
  "label": "Engineering vLLM",
  "provider": "openai_compatible",
  "base_url": "https://qwen.internal/v1",
  "api_key": null,
  "allow_unverified": false,
  "catalog_provider": "custom"
}
```

- `catalog_provider` defaults to `custom`; any other value must be a provider in the remote manifest, or the write is a `422`.
- On update, an omitted `api_key` keeps the stored key, a value replaces it, and `null` clears it. On create, omitted and `null` both mean no key. A key that is given must not be empty.
- Create and update check a candidate before touching stored state: normalise the URL, require egress to its host, call `GET {base_url}/models` with the candidate key, and require an OpenAI list envelope in reply. A failed update leaves the working connection and its key as they were.
- A probe that fails for any reason gets `422` with code `unverified_connection`, and nothing is saved. For an endpoint without useful model discovery the form offers "Save anyway", which repeats the write with `allow_unverified: true`; a model id then has to be entered by hand. A failed probe never becomes a silent unverified save.
- A duplicate label is a `409`. Health failures never delete a connection.
- Every route that reaches the endpoint checks egress for its host first; a loopback host is not egress ([`egress.md`](egress.md)).

## Live models

`GET .../models` calls `{base_url}/models` and, in parallel, `{base_url}/models?output_modalities=all`. A valid answer to the second is merged in and any failure of it is ignored: OpenRouter's default listing holds 464 of its 635 models and leaves out most of its image and all of its speech models, and an endpoint that ignores the parameter returns the same set, so no provider has to be recognised. Ids are deduplicated within the connection and sorted. A failed baseline call is a `502`, and the connection stays.

Each model's `types` come from the first of three sources that knows it, and nothing is guessed; `capability_source` says which:

1. `declared`: output modalities the endpoint publishes: text is `text_gen`, image `image_gen`, video `video_gen`, and audio or OpenRouter's `speech` `audio_gen`. Any other word, such as OpenRouter's `transcription` or `embeddings`, is a known answer that fills no slot.
2. `catalog`: the remote model manifest, [`catalog/remote/manifest/models.json`](../../surfsense_local/backend/modules/llm/catalog/remote/manifest/models.json). `scripts/refresh_remote_manifest.py` builds it offline from models.dev, keyed provider then model, with the evidence the classifier reads rather than a verdict; a person reviews the diff and commits it, and nothing fetches models.dev at runtime. A connection with a `catalog_provider` reads that provider's entry first. Otherwise, and for an id its provider does not carry, the lookup reads the maker's own entry when the id's prefix names one, otherwise the types every provider carrying the id agrees on, trying the full id and then its last path segment ([`lookup.py`](../../surfsense_local/backend/modules/llm/catalog/remote/manifest/lookup.py)). A model found with no types, such as an embedder, is known to fill no slot.
3. `unknown`: neither source knows the id.

Each listed model also carries `selectable_for`, the slots it can fill, decided by the one rule in [`selectable.py`](../../surfsense_local/backend/modules/llm/selectable.py): the types it is, or every slot but `speech_to_text` when it is unknown, since no remote speech client exists ([selection](local-models/selection.md)). The pickers read that field rather than deciding, and choosing a model applies the same rule. A model the manifest knows and cannot call, on a provider that is `unreachable` or served through another protocol, stays in the listing with `selectable_for` empty and its `unusable_reason`: the same row and reason the remote catalog gives, from the one rule in [`lookup.py`](../../surfsense_local/backend/modules/llm/catalog/remote/manifest/lookup.py) (`unusable_reason()`), and choosing it is refused with that reason. Only a connection that names its manifest provider is told this: a `custom` connection reads across providers for types alone, since what some provider cannot call says nothing about what a local Ollama or LM Studio serves, and a model no entry describes is unknown, not unusable. A model the listing does not contain, a connection whose listing fails, or an unusable model the user still wants, needs the choice repeated with `allow_unlisted: true`, the deliberate override the form's Save anyway and Use without testing send and never the default. The remote model list is fetched every time and never stored. A model's `voices` are what the endpoint publishes for it, as OpenRouter's `supported_voices`, and empty otherwise; the Try dialog offers them and starts on the first, since such a server may have no default voice. It also carries `reads_images`, false for an unusable model and otherwise from the manifest's `modalities.input` through the connection's catalog provider ([`reads_images.py`](../../surfsense_local/backend/modules/llm/catalog/remote/reads_images.py)), even for a model whose types the endpoint declares; the selection routes and chat's send check read the same function, so a model's Vision chip never disagrees with the composer ([`chat.md`](chat.md#images)). An id the manifest lacks answers no.

## The remote catalog

`catalog/remote/router.py` serves the manifest and the connections as rows ([`catalog.py`](../../surfsense_local/backend/modules/llm/catalog/remote/catalog.py)). All 8,000-odd remote rows at once would be several megabytes, so providers come first and a provider's rows when it is opened.

| Method | Path | Returns | Network |
|---|---|---|---|
| `GET` | `/llm/catalog/remote` | every provider: `connect`, its model count per type, and how many connections name it | none |
| `GET` | `/llm/catalog/remote/providers/{id}` | that provider's rows: `not_connected`, or one `unchecked` row per connection that names it | none |
| `GET` | `/llm/catalog/remote/connections/{id}` | that connection's rows checked against its live listing | that host |

- A row's `supports` carries `tool_call`, `reasoning`, `structured_output`, `context_window` and `reads_images`, the last read off `modalities.input`.
- A row carries its `availability`: `not_connected`, `unchecked`, `available`, `not_served` (retired, or the key cannot reach it), `could_not_check`, or `unusable` with a `reason`. An unusable row, from an unreachable provider or a model served through another protocol, has an empty `selectable_for`. A model served only on `/responses` is usable ([the route a model answers on](#the-route-a-model-answers-on)).
- Each connection has its own rows, because two keys to one provider can reach different models.
- A listed id the provider's manifest entry lacks, one newer than the last refresh, is added as `available`. A `custom` connection's rows are its listing and nothing else.
- An endpoint that is down leaves the manifest rows `could_not_check` with a `200`, not a `502`: an endpoint being down is not its models disappearing.
- Deprecated models are left out unless `include_deprecated=true`.
- `GET /llm/connections/{connection_id}/models` still backs the server groups, the pickers, and the checks at boot and on the dashboard that the selected remote model is still listed. Nothing in the frontend reads the two row routes yet.

## The route a model answers on

A text model answers on `/responses` when the provider its connection names records `call.route: responses` for it in the manifest, and on `/chat/completions` otherwise; a `custom` connection's models always take `/chat/completions`, since the manifest says nothing about them, and a ChatGPT connection's only `/responses` ([`call_route.py`](../../surfsense_local/backend/modules/llm/connections/call_route.py), [ADR 0050](../adr/0050-a-model-answers-on-its-own-route-with-its-connections-credential.md)). The route is the model's and the credential the connection's: one rule picks the generator for chat, titles, Studio's text, the model route and `chat-test` ([`text_generator.py`](../../surfsense_local/backend/modules/llm/connections/text_generator.py)), and the agent's provider follows the same route ([agent](agent.md#the-model-endpoint)).

A `/responses` model with an API key goes through `ResponsesChatProvider` with `ApiKey`: the request is `{model, input, store: false, stream: true}` with `max_output_tokens`, `temperature` and `text.format` for a JSON schema when asked, and a conversation's cache key only for a host [`conversation_fields.py`](../../surfsense_local/backend/modules/llm/connections/conversation_fields.py) knows takes one; a `401` is the key's (`provider_auth`), and the reply is read from `response.output_text.delta` until `response.completed`. A ChatGPT plan's token goes through the same client with `PlanToken` ([ChatGPT subscription](chatgpt-subscription.md#answering)).

## Runtime

Chat on `/chat/completions` goes through `OpenAICompatibleChatProvider(base_url, api_key)`:

- health and model listing through `GET /models`;
- a streaming `POST /chat/completions`, with an `Authorization: Bearer` header when there is a key and no provider-specific fields, except the ones that keep a conversation on the machine that cached its prompt ([`conversation_fields.py`](../../surfsense_local/backend/modules/llm/connections/conversation_fields.py)): `openrouter.ai` gets `session_id`, plus a top-level `cache_control` for an `anthropic/` model, which OpenRouter caches only behind that marker, and `api.openai.com` gets `prompt_cache_key`. The name is the chat's thread, Studio's shared system prompt and sources, or the agent's opencode session. Every other host gets neither, because a strict endpoint rejects a field it does not know, and still caches a prompt whose start does not change. A turn carrying images sends OpenAI typed parts, text then `image_url` data URLs; every other turn keeps string content. `sees_images()` answers what resolution passed it from the manifest, never asking the endpoint. The one provider-specific header: a key for `api.anthropic.com` goes as `x-api-key` with `anthropic-version`, because Anthropic's `GET /models` does not read a bearer token. Discovery and images send the key the same way ([`key_headers.py`](../../surfsense_local/backend/modules/llm/connections/key_headers.py));
- each chunk read as answer (`content`) or reasoning (`reasoning_content`, or `reasoning` as vLLM, Ollama and OpenRouter name it). `chat_deltas()` yields both, marked; `chat()` yields the answer alone, for titles, Studio and the connection check. A chunk whose `usage` reports `prompt_tokens_details.cached_tokens` is logged as the prompt tokens the endpoint reused; nothing asks for it ([`prompt_reuse.py`](../../surfsense_local/backend/modules/llm/providers/prompt_reuse.py));
- 300 seconds to the first token, answer or reasoning, since a cold model may still be loading, then 30 seconds between tokens. A long think keeps the stream alive rather than counting as a model that never started. Model listings wait at most 120 seconds and connection discovery 10;
- no context window and no token count, so chat falls back to its fixed history budget ([`chat.md`](chat.md)).

Images go through `OpenAICompatibleImageProvider`:

1. Use the connection's last successful route from an in-process cache, else `POST {base_url}/images/generations`.
2. Only on `404 Not Found` or `405 Method Not Allowed`, retry once on the other route.
3. Cache the route that worked until the process restarts.

- Every request asks for the picture itself, `response_format: "b64_json"`, so no link comes back where the model allows it. GPT image models always answer with the picture and refuse that setting with a `400`, which comes before any work, so the request is sent once more without it, and the connection is remembered as one that takes no setting.
- There is no other fallback or retry: auth, rate limit, timeout, `5xx`, a connection error, a `400` without the setting, or a malformed success. The endpoint may already have generated, and billed, an image. These surface as `NonRetryableImageError`, which a Studio job does not retry either. Route negotiation is not a retry policy.
- Both routes send `model` and `prompt`. The first entry of the reply's `data` may be `b64_json`, a base64 data URL, or an `http(s)` URL, which is downloaded as part of the connection the user allowed, with no egress decision of its own ([ADR 0078](../adr/0078-a-picture-a-connected-model-returns-is-fetched-with-its-connection.md)), without the endpoint's bearer token, and over HTTP(S) only, redirects included, at most three ([`image_response.py`](../../surfsense_local/backend/modules/llm/providers/openai_compatible/image_response.py)). Replies are capped at 28 MB and images at 20 MB, under a 180-second timeout, and the bytes must be PNG, JPEG, GIF, WebP or SVG and match any MIME type the endpoint claims.

[`resolution.py`](../../surfsense_local/backend/modules/llm/resolution.py) turns a model type's selection into a provider for chat, titles and Studio; the connection routes build their own for discovery and tests:

```text
text_gen          llamacpp                   → the supervised llama-server
                  openai_compatible + id     → load the connection → chat provider
                                                 (auth_kind chatgpt → the Responses generator)
image_gen         sdcpp                      → the image provider at sd-server's loopback URL
                  openai_compatible + id     → load the connection → image provider
```

Loading a connection runs the egress check for its host. The bundled sd-server speaks `/images/generations`, so it is a new selection target rather than a new protocol; being loopback, it needs no key and takes no egress decision. Chat, thread titles and every step where Studio's `text_gen` model writes use the generation resolver; `image` and `infographic` also use the image resolver ([`studio.md`](studio.md)).

## Trying a model before assigning it

- `chat-test` streams one answer from the chosen model, by default to a prompt asking for one short sentence, capped at 1,024 tokens and 600 characters, so a model whose capability is `unknown` can be seen answering before it becomes the chat model. An empty reply is a `502`, which is what a reasoning model returns when it spends the whole budget thinking. An error the model sends inside its stream is a `502` as well, with its message, like a request the endpoint refuses, rather than the text before it passed off as the answer.
- `image-test` generates one image, by default a blue circle on white, through the real image client and returns the bytes with `Cache-Control: no-store`. It creates no artifact.
- `speech-test` voices the `prompt` sent, the Try dialog's line in the interface's language, through the podcast's speech client, in the `voice` sent, and returns the audio with `Cache-Control: no-store`. Without one the request carries no `voice`, so the server speaks in its own default where it has one, and says so where it has none; no voice is assumed. The Try dialog has a voice field for audio models and plays the clip: optional, unless the model publishes its voices, when it suggests them, takes any id typed and holds the test while empty.
- `GET`, `POST` and `DELETE /llm/selection/audio_gen/voices` read the audio selection's voices (the server's list, else the model's published ones with the user's, else the user's; `added` names those removing can take away), add one once the server has voiced the `text` sent (`502` with the server's words when it refuses), and remove one. A model on this computer is a `409`.
- Selecting a model never runs inference. The server group offers a test before the model is used, and "Use without testing" for a trusted internal endpoint, whose first real request then reports any error normally. Image tests run only on an explicit action, because they are real inference and may cost money.

## ElevenLabs

ElevenLabs does not speak the OpenAI API, so it has its own client ([`providers/elevenlabs/`](../../surfsense_local/backend/modules/llm/providers/elevenlabs/)) behind the same connection ([ADR 0084](../adr/0084-elevenlabs-is-a-connection-with-its-own-client.md)). It fills `audio_gen` alone ([`serves.py`](../../surfsense_local/backend/modules/llm/connections/serves.py)). OpenRouter's ElevenLabs models are unrelated to it and stay as any server's.

- `GET /llm/connections/elevenlabs` says which slots offer it, and `POST` with `{label, api_key}` creates one at the fixed `https://api.elevenlabs.io`. It reads `GET /v1/models` and `GET /v2/voices` with the key first, which spends no credits: a key that cannot, or a reply that is not those lists, is a `422` with code `elevenlabs_refused` and ElevenLabs' own sentence, which names a missing permission, and nothing is saved. Whether it may voice cannot be checked without voicing a line.
- `PUT` takes a new name and, when one is sent, a new key, checked the same way; a refused key leaves the old one. The address cannot be edited, and a `null` or empty key is a `422`, since this connection is nothing without one.
- `connection_models()` answers with the models whose `can_do_text_to_speech` is true, without the Turbo models ElevenLabs deprecated, which it lists with no flag. Each carries the account's voices as `{id, label}`.
- A voice's name, gender and languages come from the account and the model, so the brief groups by gender and offers what that model speaks ([Studio](studio.md#on-a-server)). The account's own and the premade voices come first, because a brief opens on the first two. A Free account is not offered the Voice Library voices its list carries, since voicing one is a 402: those that are neither premade, cloned nor generated and that it does not own, because only Professional clones can be shared there and `is_owner` may be null; that takes `user_read`, an optional permission, and without it they stay and the refusal explains itself.
- Voices sharing a name are told apart by their id, so every label in the list differs, since nothing makes names unique and a picker chooses by what it shows. A voice added while the list was down stays in the list once it is back, as a brief may be using it.
- An account with no voices it can use, or a list ElevenLabs refuses, is not called a list: the voices route answers `source: saved` and a `problem`, `no_usable_voices` or `list_failed` with ElevenLabs' words, so Settings says which and still takes a voice by id, and a job is refused with that reason ([`elevenlabs_roster.py`](../../surfsense_local/backend/modules/llm/voices/elevenlabs_roster.py)). What was last read is held for the process, for that key, through a 5xx or a failed connection, because one failed request at Generate should not refuse a good brief; a 4xx, such as a revoked key, drops it, because that has to show.
- [`speech_client()`](../../surfsense_local/backend/modules/llm/connections/speech_client.py) is the one rule for what voices a model, for podcasts, `speech-test` and adding a voice.

## Gradium

Gradium does not speak the OpenAI API either, so it has its own client ([`providers/gradium/`](../../surfsense_local/backend/modules/llm/providers/gradium/)) behind the same connection, with `auth_kind = 'gradium'` ([ADR 0099](../adr/0099-gradium-is-a-second-connection-with-its-own-client.md)). It fills `audio_gen` alone ([`serves.py`](../../surfsense_local/backend/modules/llm/connections/serves.py)).

- `GET /llm/connections/gradium` says which slots offer it, and `POST` with `{label, api_key}` creates one at the fixed `https://api.gradium.ai/api`. The label and key are trimmed and either being blank returns `422`, as does a key with a non-ASCII character, which the `x-api-key` header cannot carry. It requires the `host:api.gradium.ai` grant first, as ElevenLabs does, so the app asks **Allow** at Connect rather than when the models fail to list; a refusal saves nothing. Nothing is asked of Gradium when it is saved, so the key is first checked when its voices are read or a podcast is voiced.
- `PUT` takes a new name and, when one is sent, a new key. The address cannot be edited, and a supplied key is trimmed and rejected with `422` if null, blank or not ASCII.
- `connection_models()` answers with `full-duplex-tts` without asking, since Gradium lists no models.
- Its voices are Gradium's: [`catalog.py`](../../surfsense_local/backend/modules/llm/providers/gradium/catalog.py) reads `GET /voices/?include_catalog=true` with the key, 1,000 a page (the API answers 100 by default, and held 1,876 in December 2026), the account's own and the catalog in the order Gradium ranks them, each with its name, gender and language. Voices sharing a name are told apart by the start of their id. The roster answers `source: published`: the catalog, then any id the user typed that it lacks, such as Gradium's default voice, which the catalog leaves out. A catalog that cannot be read answers `source: saved` with the typed ids and a `list_failed` problem in Gradium's words, and another id can still be typed. Only then is `voices_page` `https://studio.gradium.ai/`, in the voices route and in the brief's `voiced_by`, so **Voices for this model** and the brief with no voices say to pick them in Gradium Studio and link there, beside the problem when there is one. The brief route answers `max_speakers: 3` for Gradium, which voices no more in one session, and 6 otherwise; the form adds no speaker past it, and the brief's check refuses a job with more before its outline is drafted.
- [`speech_client()`](../../surfsense_local/backend/modules/llm/connections/speech_client.py) gives it Gradium's client, which voices the whole episode in one WebSocket session ([Studio](studio.md#on-a-server)).
- **Use Gradium** on the audio slot's **Add model** page connects it, beside **Use ElevenLabs**, with a name and a key. Its dialog, and the edit dialog, say that Gradium's catalog is offered and that any other voice is added by id from Gradium Studio, with **Open Gradium Studio** linking to `https://studio.gradium.ai/`, the one page of that site [`external-url.ts`](../../surfsense_local/electron/src/main/external-url.ts) lets through.

## Where keys live

Keys are protected by envelope encryption ([ADR 0018](../adr/0018-keychain-envelope-encryption.md)):

- Electron keeps one per-install secret: 32 random bytes, hex-encoded, encrypted with Electron's `safeStorage` (the OS keychain) into `secret.bin` in its userData folder, `<data dir>/electron/`. If that file is missing, Electron mints a new secret rather than refusing to start. If the keychain will not decrypt it, after a reinstall, a keychain reset or a refused prompt (as a build from a new Apple team triggers), Electron moves it aside as `secret.bin.unreadable`, never overwriting it, and starts on a new secret; at each launch it tries the old file first, and once the keychain opens it again it is `secret.bin` once more, with the keys saved under it readable. When the keychain cannot encrypt at all, that run's secret stays in memory and nothing is written ([ADR 0091](../adr/0091-an-update-key-vouches-for-every-update-from-2-4-0-on.md)). `safeStorage` names its keychain item after the app, so development runs as "SurfSense Dev" and never reads or recreates the installed app's key.
- On Linux without a keyring, `safeStorage` falls back to plain-text encryption so the app still boots.
- Electron passes the secret as `SURFSENSE_LOCAL_SECRET` to the API and both workers, and to no other sidecar. The sidecars make the calls, so they need the keys, which is why the secret cannot stay inside Electron.
- [`shared/secrets.py`](../../surfsense_local/backend/shared/secrets.py) derives a Fernet key from the SHA-256 of the secret and encrypts each connection's key into `provider_connections.api_key_ciphertext`. Revision `0007` dropped the plaintext column. `ProviderConnection.api_key` encrypts on write and decrypts on read.
- A bare `uv run` with no secret in its environment creates `<data dir>/secret`, 32 random bytes hex-encoded with mode `0600`, and logs a warning. The secret then sits next to the database it protects.
- Ciphertext this install's secret cannot open, after a new secret was minted or a backup was restored on another machine, raises `UnreadableSecretError`. The API answers any route that hits it with `409` and code `unreadable_secret`: the request is valid, the server is healthy, and the stored key is what has to be entered again.
- Whether the saved chat model can be used has one answer, [`checkAvailability`](../../surfsense_local/frontend/src/features/models/selection/availability.ts), which startup and the dashboard both call: `available`, `gone` (no longer in its list), `needs-consent` (egress to its host is off) or `unusable` (an unreadable or rejected key, an unreachable endpoint, anything else). A failed check never fails startup, and never clears the saved choice: the model stays in the picker so it can be checked again once fixed.
- The dashboard checks again when the model changes, when Settings closes (a key entered again, egress switched, a connection edited) and after **Allow…**, so fixing the cause in Settings clears the notice without a reload. Startup's answer is its first status, so the same model is not checked twice.
- `unusable` holds the composer, and a notice attached above it names the reason from the error's code and opens Settings › Text gen ([`model-issue-notice.tsx`](../../surfsense_local/frontend/src/features/chat/model-issue-notice.tsx)). `needs-consent` holds it too, with a notice that names the host: **Allow…** opens the egress consent dialog and **Open settings** opens Settings › Network, so a send never raises the dialog. `gone` offers **Set up model** with no notice.
- `GET /llm/connections/{id}/models` answers an endpoint's failure with `502` and a code by exception type and status, never the message text: `provider_auth` (401, 403), `provider_rate_limited` (429), `provider_unreachable` (no connection or a timeout), otherwise `provider_error` ([`discovery_failure.py`](../../surfsense_local/backend/modules/llm/connections/discovery_failure.py)).
- A key is never logged or returned.

## Frontend

- Each model section in Settings shows, as a group under the local models, every connection whose `serves` includes that section's slot. `serves` comes from one backend rule ([`serves.py`](../../surfsense_local/backend/modules/llm/connections/serves.py)): every slot but `speech_to_text` for a key connection, `text_gen` alone for a ChatGPT one, `audio_gen` alone for ElevenLabs and Gradium. The section's empty state counts only those connections. A group loads its models only when opened, so a slow or failed endpoint does not hold up the others, and lists only those whose `selectable_for` includes that section's slot; the model in use, if it comes from that server, stays shown above the list whether the group is open or closed. Open, its list scrolls inside its own capped-height area rather than lengthening the page. A model's row shows its type chips, and a Vision chip when `reads_images` is true. A model is assigned after an optional test; an exact ID the listing lacks can be typed in. A new connection is added from **Use a server** on the section's **Add model** page. Adding and editing a connection happen in a dialog over the page. Saving a new connection returns to the list with its group open on its models, since choosing one is why it was added; saving an edit only refreshes.
- Edit and Disconnect sit on each group. Edit opens the same form in that dialog. A connection can fill every slot but `speech_to_text`, so Disconnect names each model it will clear, Chat, Image or both, whichever section it is disconnected from.
- Onboarding's chat step uses the same groups and the same dialog; with nothing connected yet, its **Connect** opens the dialog directly, and saving opens the server page on the new connection's models.
- The connection form picks a provider from the remote manifest, through `GET /llm/catalog/remote`, or "Local or custom server". A ready provider fills its URL, which stays editable so a proxy in front of it still works; a provider that needs account details asks for each field and builds the URL from its template; a provider that needs a URL leaves it to the user; an unreachable one is listed, disabled, with its reason. A provider that takes no key, a loopback server, hides the key field. "Local or custom server" leaves the URL to the user, since its port is whatever its owner set, with `http://localhost:11434/v1` as placeholder text only; a loopback server the manifest lists, such as LM Studio, fills the manifest's URL like any ready provider. The save sends `catalog_provider`.

## OpenCode's Console

`opencode`, shown as OpenCode Zen, and `opencode-go` take a Console API key, the only sign-in [OpenCode's docs](https://opencode.ai/v2/docs/console/harnesses) give for calling models. Go, a subscription, also has its own row, **Use your OpenCode Go plan**, after the Claude plan's on Settings' **Add model** page and onboarding's text step, wherever the catalog can reach `opencode-go` and lists models of the slot's type ([`opencode-go-option.tsx`](../../surfsense_local/frontend/src/features/models/remote/connections/opencode-go/opencode-go-option.tsx)). **Connect** opens the connection form with OpenCode Go chosen and its URL filled; any connection whose `catalog_provider` is `opencode-go`, however it was added, makes the row read "Connected as" its name and offer **Show models**. Zen is a balance, not a plan, so it stays in the form's provider list alone. These rules come from those docs, and from how the Console answered live on 5 Nov 2026 where the two differ:

- **Every paid text model answers on `/chat/completions`.** The Console translates between APIs, so the manifest records no native protocol for these providers, even though models.dev does ([`opencode_console.py`](../../surfsense_local/backend/scripts/remote_manifest/opencode_console.py)).
- **A free model is listed but unusable on `opencode`, and usable on `opencode-go`.** The docs promise a `403` outside OpenCode, but the same account's Go key got a reply from `beam-free`, and its Zen key got a `429` `FreeUsageLimitError` from all five free models tried. On `opencode`, a model is free by its zero price, not its name, because `big-pickle` has no `-free` in its id. The live list's price decides, so a new free model needs no manifest refresh ([`opencode_free_models.py`](../../surfsense_local/backend/modules/llm/connections/opencode_free_models.py)). That price field is undocumented, so a list without a readable one falls back to the manifest.
- **A refusal no retry fixes shows the Console's words.** A `400`, a `402`, a `403` or the free limit's `429` names what is missing: funds, a privacy setting, access or a model. The docs promise the `403` for free models, though the Console did not send one live, and it may have other causes, so nothing is added to its words. Chat and the agent both report `provider_refused` with those words, the agent because the relay codes the body it hands opencode, and a chat test answers with them alone ([`console_refusals.py`](../../surfsense_local/backend/modules/llm/connections/console_refusals.py)). Any other `429` carries no code, since waiting fixes it: chat reports it as `provider_rate_limited`, and the agent as `unknown`.
- **The model list has its own address.** It is `/inference/v1/models` or `/inference/go/v1/models`, not under the base URL ([`model_list_url.py`](../../surfsense_local/backend/modules/llm/connections/model_list_url.py)). A wrong key gets a `401` there, so saving a connection still checks the key.
- **Saved connections moved.** Revision `0036` rewrites the old `/zen/v1` and `/zen/go/v1` defaults to the documented URLs, leaving any other address alone.
- **Every chat request carries `x-opencode-session` and `User-Agent: SurfSense`** ([`conversation_headers.py`](../../surfsense_local/backend/modules/llm/connections/conversation_headers.py)). Go requires the session on every request, so one outside a conversation gets a session of its own. Chat and the agent's model endpoint both send them.

## Known gaps


- A connection's `label` is unique case-sensitively on a database built by the migrations, whose rebuilds dropped the `NOCASE` the model declares.
- A model on an endpoint the manifest does not carry never reads images here, even when its listing declares `image` input: discovery reads only output modalities, and nothing is stored at selection to carry the endpoint's word to the send ([ADR 0034](../adr/0034-vision-is-the-runtimes-answer-stored-nowhere.md)).
