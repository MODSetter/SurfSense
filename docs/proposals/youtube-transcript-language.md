---
status: proposed
code:
  - surfsense_local/backend/modules/documents/web_sources/youtube_reading/
  - surfsense_local/backend/modules/documents/web_sources/background_pull/
  - surfsense_local/frontend/src/features/sources/
---

# Choosing a video's transcript language

> A video added from YouTube keeps the transcript in the language it was recorded in, as today. When YouTube lists caption tracks in other languages too, the source's menu gains **Transcript language**, and picking one reads the video again in that language. Nothing is asked of YouTube until the user picks.

Today a video's source holds one track, the spoken language's, and the user has no say ([web sources](../architecture/web-sources.md), A video). That is the right default: the source holds what was said. It leaves out a reader who does not read that language. YouTube now dubs many videos into a dozen or more languages and generates a caption track for each dub, and creators upload subtitles of their own, so the track the user could read is often already there, one request away. [#2514](https://github.com/MODSetter/SurfSense/pull/2514) makes the default pick the original audio's track on a dubbed video; this proposal builds on it.

## What changes

| | Today | With this |
|---|---|---|
| The transcript a video is added with | the spoken language's | the same |
| A video with tracks in other languages | they are ignored | the source's menu offers **Transcript language**, listing each language, the current one ticked and the spoken one marked "original" |
| A video with one language | no choice | no menu item |
| Picking a language | not possible | one consent question for `www.youtube.com` if it is not allowed, then the pull runs again and the source's text is replaced |
| `document_metadata` of a video's note | `{source_url, puller}` | adds `transcript_language`, the language held, and `transcript_languages`, each one the video offers and which is the original |
| The Add from the web dialog | a row and **Add** | unchanged |
| The agent's `read_youtube_transcript` | the spoken language | unchanged |

## Decisions

- **The original stays the default, and another language is only ever the user's pick.** The rule in `transcript_tracks.py`, never a translation or a dub's track, guards against the app choosing one silently, which is the bug #2514 fixes. A track the user chose by name is not that. The source's **Transcript** fact already names the track it holds, so a dub's captions are never passed off as what was said.
- **The choice comes after adding, not in the dialog.** A row is shown without a call to YouTube: "a preview would cost as much as the pull". A picker in the row would need the track list for every video row before the user has asked for any of them, and would move the consent question from **Add** to the moment results appear. The pull already fetches the track list, so recording it costs no request, and the choice appears where the transcript is.
- **Only tracks YouTube lists are offered.** That is a person's subtitles and the generated track of each dub. YouTube's on-demand machine translation of a track into any language (`translationLanguages` in the player's answer) is not offered: it is a different request, it yields a translation of captions rather than captions of anything spoken, and its list would run to over a hundred languages on every video.
- **One entry per language, a person's track before YouTube's.** The same order the default uses. `en-GB` and `en` are one entry.
- **A pick replaces the source's text; a link stays one source.** Add finds a link already in Sources by `$.source_url` and does not add it again. Keeping one note per language would break that rule and put the same video in a chat's context twice. A user who wants two languages has no way to hold both, which this accepts.
- **The pick is remembered on the note.** `transcript_language` is what **Retry** reads, so a failed pull is retried in the language asked for. A language the video no longer offers falls back to the default order and the note records what it got.
- **Language names come from the code, in the app's language.** `Intl.DisplayNames` names `bn` as "Bangla", "Bengalisch" or "ベンガル語" without a message per language. YouTube's own labels come in the language of its request and are not stored.
- **The agent's tool keeps reading the spoken language.** It reads on its own, and a model picking a dub would be the silent choice the rule forbids. An argument for it can follow if a use appears.

## Seams

- **`youtube_reading/`**: `chosen_track()` takes the language asked for, ahead of every other rule, and `read_video()` returns the languages offered beside the text.
- **`background_pull/`**: the pull passes the note's `transcript_language` to the read and writes both keys back.
- **One new route**, `POST /workspaces/{workspace_id}/documents/{document_id}/web/transcript-language` with `{language}`: `404` for a note that is not a video's, `422` for a language the note does not list, otherwise it sets the key, marks the note `pending` and queues `pull_web_source`. The hosts are asked about on this click, as on Retry ([ADR 0060](../adr/0060-one-consent-question-per-user-action.md)).
- **`features/sources/`**: the menu item and its submenu, shown when `transcript_languages` holds more than one.

## Not decided here

- **What a replaced transcript does to chats that cited it.** The note is indexed again, as an edited note is. Whether an old citation should say its text has changed belongs with citations, not here.
- **A general refresh.** Reading a source again from its link is a Known gap of web sources. This reads again only to change the language, and does not close it.
- **Sources added before this ships.** They carry no `transcript_languages`, so they show no menu item until pulled again. Whether to offer that is left open.

## Checks

- Unit: `chosen_track()` returns the language asked for, a person's track before YouTube's, and falls back to the default order when the video does not offer it.
- Unit: the pull writes `transcript_language` and `transcript_languages`, and a Retry reads the first.
- Route: a video's note with two languages changes and queues a pull; a page's note answers `404`; a language not listed answers `422`; a host turned off answers `403 egress_disabled`.
- Frontend: the menu item shows only with more than one language, ticks the one held and marks the original.
- By hand: add `https://www.youtube.com/watch?v=evmxl4KGqbY`, which is spoken in English and dubbed into 16 languages, then pick German and read the source.

The change that completes the work updates [web sources](../architecture/web-sources.md), the user guide at `www/content/docs/v2/guides/add-from-the-web.mdx`, and the interface strings in every language.
