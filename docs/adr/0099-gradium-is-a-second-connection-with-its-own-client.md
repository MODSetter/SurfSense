# ADR 0099: Gradium is a second connection with its own client, voicing the episode in one session

- **Status:** Accepted
- **Date:** 2026-12-22
- **Source:** maintainer review of [#2542](https://github.com/MODSetter/SurfSense/pull/2542), which asked for this record before a second connection that does not speak the OpenAI API

## Context

[ADR 0015](0015-openai-compatible-connections.md) makes a connection an endpoint that speaks the OpenAI API, and [ADR 0084](0084-elevenlabs-is-a-connection-with-its-own-client.md) made ElevenLabs the single exception. [Gradium's Full-Duplex TTS](https://docs.gradium.ai/guides/full-duplex-tts) voices a whole dialogue in one WebSocket session, each line tagged with its speaker, so the hosts can hear and react to one another: they can overlap and interrupt.

The current gateway cannot offer that. `/audio/speech` takes one text and one voice per request, so generating a podcast through it would join voice lines apart with a pause, whatever the model behind it can do.

## Decision

- Gradium is a connection with `auth_kind = 'gradium'`, as ElevenLabs already is. `provider` stays `openai_compatible`, which the table's check requires, and `auth_kind` says which API it speaks. It fills `audio_gen` alone, at the fixed `https://api.gradium.ai/api`.
- It has its own client under [`providers/gradium/`](../../surfsense_local/backend/modules/llm/providers/gradium/), using `websockets`.
- **The whole script goes to `api.gradium.ai`.**, with one session per episode sent to `wss://api.gradium.ai/api/speech/tts`.
- It goes through the same `host:api.gradium.ai` grant as any connection ([egress](../architecture/egress.md)), asked once and turned off in Settings > Network.

## Consequences

- An episode is one request, so a failure late in the session voices nothing. A cancel is looked for before each line is sent and every second while Gradium's messages are awaited; one during the connection, at most 10 seconds, or a send is seen once that ends.
