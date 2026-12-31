# The local model catalog

> **Partly built.** This page describes the local catalog as the code stands. The [model catalog proposal](../../proposals/model-catalog.md) is in progress: the one screen with Source and Capability filters and searched image models are still to come, and this page moves to `model-catalog/local.md` when that work ships.

The model screen offers local models from four origins, all as one row shape:
curated models from a packaged manifest of pinned builds, priced offline; files
already in the models folder, judged from their own headers; files other apps
downloaded, found in those apps' own folders and used where they lie
([below](#models-other-apps-downloaded)); and a search over every GGUF repo on
Hugging Face, which needs the network and is absent when egress is off. Every build is priced by the same fit estimate ([`fit.md`](fit.md)).
Only curated models are ever recommended, as a model or as a build. Installs key
on an opaque id the server mints, so the renderer can never name a download.

**Code:** [`surfsense_local/backend/modules/llm/catalog/local/`](../../../surfsense_local/backend/modules/llm/catalog/local/), [`engines/llamacpp/elsewhere/`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/llamacpp/elsewhere/), [`surfsense_local/backend/modules/llm/providers/llamacpp/download.py`](../../../surfsense_local/backend/modules/llm/providers/llamacpp/download.py), [`surfsense_local/backend/scripts/refresh_local_manifest.py`](../../../surfsense_local/backend/scripts/refresh_local_manifest.py), [`surfsense_local/backend/scripts/local_manifest/`](../../../surfsense_local/backend/scripts/local_manifest/), [`surfsense_local/frontend/src/features/models/local/`](../../../surfsense_local/frontend/src/features/models/local/)
**Decisions:** [ADR 0014](../../adr/0014-two-tier-model-catalog.md), [ADR 0017](../../adr/0017-egress-off-by-default.md), [ADR 0026](../../adr/0026-curated-order-is-list-position.md), [ADR 0027](../../adr/0027-egress-consent-per-host.md), [ADR 0093](../../adr/0093-a-gguf-another-app-downloaded-is-used-where-it-lies.md)

## Four origins, one row

| | Curated | Downloaded | Elsewhere | Search |
|---|---|---|---|---|
| Source | `manifest/models.json`, packaged | the models folder | other apps' folders, and files a person picks | `huggingface.co` |
| Network | none | none | none | required, egress gated |
| Priced from | committed `shape`, exact | the file's header, exact | the file's header, exact | file sizes, an estimate |
| Type and support from | committed `evidence` and GGUF keys | the file's header | the file's header | the repo's tag and file names, then the header at install |
| Default and recommended build | yes | no | no | no |
| Can be starred | yes | no | no | no |

Every row is a `LocalRow` ([`rows.py`](../../../surfsense_local/backend/modules/llm/catalog/local/rows.py)), its `origin` one of `curated`, `downloaded`, `elsewhere` or `search`:
its types (for an image model, the `tasks` its entry names: `generate` is `image_gen`, `edit` is `image_edit`), to which the route adds `selectable_for` ([`selection.md`](selection.md)), its support
(`context`, `reads_images`, `tools`, `reasoning`), whether the bundled runtime can
run it and why not, the `engine` that offered it, its builds, the build it leads
with and why, and the star. A voice model's row adds `voicing`: the memory measured while
voicing, the voice count and the languages, from its manifest entry. A speech
recogniser's adds `transcription` instead: `peak_mb`, the memory of a first
request with the load; `window_s`, the longest window a request carries;
`detects_language`; and `languages`, the ISO 639-1 codes it is listed for, best
first. Each build is a set of files with roles, and carries
its fit, badge, whether it is installed, whether it is recommended, and whether it
reads images. An image or audio build's `fit` and `badge` are `null`: neither
sd.cpp nor audio.cpp has a fit estimate, so the row states the download size and
nothing about this machine, and nothing blocks its install. The screen renders these fields and computes none
of them.

`GET /llm/catalog/local` returns llama.cpp's rows, then sd.cpp's, audio.cpp's and onnxruntime's.
sd.cpp's are the six curated image models and two video models, only when Electron handed the API an
images folder, which it does only when it staged sd-server, in dev or packaged
([`sidecars/boot.ts`](../../../surfsense_local/sidecars/boot.ts); [packaging](../packaging.md)).
audio.cpp's are the three curated voice models and the two speech recognisers,
Nemotron 3.5 ASR Streaming 0.6B and Canary 180M Flash, only when Electron handed the API an audio
folder, which it does only when it staged audio.cpp's server.
onnxruntime's are the curated embedders, then any Hugging Face embedder
downloaded and checked ([embedding](../embedding.md)), always: they run in the API and the
workers, so no runtime has to be staged. An embedder row adds `description`, what
it is for, which onboarding's search step shows; it has no fit, and can be
selected for nothing ([selection](selection.md)).

## One slice per engine

Only what every engine shares lives at `catalog/local/`. Each engine is a slice
under [`engines/`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/), with its sub-parts grouped into folders:

```text
catalog/local/
  build.py  listed_file.py  quantization.py  classifier.py  installs.py  rows.py
  manifest/                 the entry envelope, strict config, loader, models.json
  install/                  plan.py, codes.py, download.py (one path for every engine), tickets.py
  install_jobs/             jobs.py (queue, cancel, feed), steps.py, describe.py, router.py
  engines/
    engine.py               the seam: what every engine answers
    registry.py             which engine runs which type, and the entry fields each reads
    llamacpp/               engine.py, manifest_fields.py, support.py, pricing.py,
                            builds/, rows/, models_folder/, search/
    sdcpp/                  engine.py, manifest_fields.py, evidence.py,
                            builds/, rows/, images_folder/
    audiocpp/               engine.py, manifest_fields.py, evidence.py,
                            builds/, rows/, audio_folder/
    onnxruntime/            engine.py, manifest_fields.py, rows.py, spec.py
  service.py  router.py  schemas.py  dependencies.py  search_cache.py
```

[`engine.py`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/engine.py) is the one seam the service and the routes
speak to. Each engine answers where its files land (`folder`) and where each
file of a build lands in it (`landing`), its rows, whether it `holds` an installed model, the `check` before a download, the steps
`after_install` (llama.cpp rewrites the preset, waits for the router and warms
the model; sd.cpp has nothing to do, since sd-server takes its model at launch,
for the Studio job that needs it;
audio.cpp rewrites `server.json` for a voice model, and writes
`transcription.json` for either), what to settle `after_remove` (audio.cpp
rewrites `server.json` and writes `transcription.json`), and what to do
`on_startup` (llama.cpp writes the preset; sd.cpp records legacy downloads;
audio.cpp writes both).
When a catalog read finds a readable llama.cpp model copied into the folder
that the preset does not name, it rewrites the preset once; later reads with no
new model leave it alone, so Electron does not restart the router repeatedly.
The selection an install fills is the row's first slot, or the type the request
names, under the engine's `provider`; audio.cpp fills `audio_gen` with a voice
model and `speech_to_text` with a recogniser.

| | [`engines/llamacpp/`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/llamacpp/) | [`engines/sdcpp/`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/sdcpp/) | [`engines/audiocpp/`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/audiocpp/) | [`engines/onnxruntime/`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/onnxruntime/) |
|---|---|---|---|---|
| Evidence | GGUF metadata keys | tensor names, as sd.cpp dispatches on them (`evidence.py`) | the family key, read from the header's front (`evidence.py`) | the repo config's `model_type`, and its pipeline tag |
| Manifest fields | `context` (required), `shape`, `template`, `sampling` | `image` defaults, or `video` ones for a video model: one of them (required) | `audio` for a voice model: voices, languages, sample rate, measured memory; or `transcription` for a recogniser: languages, locales, request options, window, measured memory (one of them, required) | `embedding`: width, pooling, normalisation, prefixes, `max_tokens`, `semantic_weight`, `batch`, and `parity` for a converted build (required) |
| Which files make a build | every build a repo offers, each with the repo's projector (`builds/in_repo.py`) | a GGUF at the repo's root, with the VAE and text encoder the entry names from their own repos (`builds/in_repo.py`) | every GGUF in the model's own folder of a shared repo, alone (`builds/in_repo.py`) | the ONNX weights the entry names, with the repo's `tokenizer.json`, which every build must carry |
| Default build | the build the entry names as `default_quantization` (Spark-X2.6-4B's `Q8_0`), else the first in a preference order led by `UD-Q4_K_XL` (`builds/choice/`) | the first the entry pins, in its reviewed order (`builds/choice.py`) | the first the entry pins, in its reviewed order (`builds/choice.py`) | its only build: another would be another vector space |
| Its folder | `models_folder/`: the scan, the preset, readiness | `images_folder/`: its files, where each lands, legacy downloads, the installed image; `launch.py`: its flags | `audio_folder/`: its files, the installed voice models and recognisers, `server.json` and `transcription.json` | `embeddings/<id>/` under the data directory, not the models pack, which a packaged app ships read-only; bge-small is read in place from the pack |
| Also | support, pricing, the recommended build, the lead build, the star, search | | | `spec_for`: an entry as the spec an index stores |

A slice holds what the catalog knows about a runtime. Running it stays outside
`catalog/`: the clients in `providers/`, and `fit/`, which prices llama.cpp.

## The manifest

`catalog/local/manifest/models.json` is source, not build output: a script
writes it, a person reads the diff in a pull request, and packaging bundles the
committed file. Position in `models` is the only preference signal, most
preferred first, and nothing in it is a score.

```jsonc
{
  "schema_version": 1,
  "refreshed_at": "2026-09-23",
  "models": [
    {
      "id": "qwen3-8b", "name": "Qwen3 8B", "family": "Qwen3", "publisher": "Qwen",
      "description": "…", "license": "apache-2.0", "source_repo": "Qwen/Qwen3-8B",
      "aliases": ["Qwen/Qwen3-8B", "Qwen/Qwen3-8B-GGUF", "bartowski/Qwen_Qwen3-8B-GGUF"],
      "evidence": { "architecture": "qwen3", "pipeline_tag": "text-generation", "parameters_b": 8.19 },
      "context": 40960,
      "template": { "tools": true, "reasoning": true },
      "sampling": { "origin": "unsloth/Qwen3-8B-GGUF@a6adef13…/params", "thinking": { … } },
      "image": null,
      "shape": { "block_count": 36, "head_count_kv": 8, … },
      "builds": [                                    // smallest first; order carries no preference
        {
          "quantization": "UD-Q4_K_XL",
          "files": [
            { "role": "weights", "repo": "unsloth/Qwen3-8B-GGUF", "upstream_repo": null,
              "revision": "a6adef13…", "path": "Qwen3-8B-UD-Q4_K_XL.gguf",
              "size_bytes": 5135…, "sha256": "…" }
            // a vision build adds { "role": "projector", …, "gguf": { "clip.has_vision_encoder": true, … } }
          ],
          "validated": { "llama_cpp": null }
        }
      ]
    }
  ]
}
```

- **Every file is pinned** to a commit and a sha256, so a quantizer renaming or
  re-uploading on `main` cannot change what is downloaded, and every download is
  verified.
- **Vision is a file, not a label.** A build that reads images lists its projector,
  with the projector's own GGUF keys under llama.cpp's names.
- **`parameters_b` is counted from the tensor table.** No size, parameter count
  or architecture is read from a filename. Names only sort files into builds
  ([below](#which-files-make-a-build)) and give the quantization label, which
  keeps a quantizer's prefix (`UD-Q4_K_XL`) because the preference order ranks it.
- **`shape` is optional** for a model the llama.cpp estimator does not price.
- **An entry carries its engine's fields and no others.** The classifier reads
  `evidence`, the registry names the engine, and the engine names the fields it
  reads and the ones it needs. A text model needs `context`; an image model
  needs `image` defaults, a video model `video` ones, never both; an audio.cpp
  voice model needs `audio` and a recogniser `transcription`, never both, the
  one its type names; and none of them carries
  `context`, `shape`, `template` or `sampling`, because sd.cpp and audio.cpp read
  none of them. A field no engine reads would be reviewed and trusted while doing
  nothing. `validated` records `llama_cpp`, `sd_cpp` or `audio_cpp`, the runtime
  build a person ran the build on.
- **An audio model commits its voices and its memory**, because audio.cpp's server
  reports neither. `audio` holds the voices, each with an id, a label, a gender
  (`female` or `male`, from Kokoro's and Supertonic's voice ids and Kitten's
  `config.json`) and a language (none for a voice that speaks every listed
  language), the languages,
  the sample rate, and `peak_mb` measured while voicing at the server's default
  chunk size with every chunk full, since audio.cpp sizes its working memory for
  a request's longest chunk, with `chunk_steps`, smaller chunk sizes and their
  peaks, where one was measured. A model needs at least two voices, since a podcast has two
  speakers; ids do not repeat, and a voice speaks only listed languages.
- **A recogniser commits its languages and its memory**, which the server states
  neither. `transcription` holds the sample rate windows are sent at; `peak_mb`,
  measured on the first request with the load; `window_s`, the longest window a
  request carries; `detects_language`; `languages`, the ISO 639-1 codes the
  screen lists, those measured usable, best first; `family_codes`, the locale
  the family takes for each (Nemotron takes `ja-JP`); `detected_only`, locales
  it may detect without being listed for them; and `request_options`, written
  as the server entry's `default_request_options`, since the multipart routes
  take none. The schema refuses a language listed twice, a `family_codes` key
  outside `languages`, a `detected_only` key inside it, a listed language with
  no `family_codes` locale for a family that takes locales, since pinning it
  would send the bare code, and a locale or request
  option the family does not take at the pinned server: `RECOGNISER_FAMILIES`
  in [`manifest_fields.py`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/audiocpp/manifest_fields.py)
  copies each family's locales from its model spec and its options from its
  `loader.cpp`, audio.cpp v0.8.2's.
- **`aliases` fold a download into its curated row.** A downloaded file shows as
  a curated build when its install record names the model's `source_repo`, an
  alias or a build's repo with the same quantization, or, with no record, when
  its file name is the build's own.

The shipped twenty-four, most preferred first within each type. Seven chat
models. Qwen3.8 27B (8 builds from `unsloth/`, reads images) leads, as the one
local model whose remote runs passed the agent ladder. Then Nemotron 3.5 Bolt
E4B (7 builds from `unsloth/`, reads images), whose licence, OpenMDW-1.1, is
`other` on the card, above Spark by the maintainer's call of 23 Nov 2026 as the
more reliable of the two in Studio; Spark-X2.6-4B (`Q4_K_M` and `Q8_0` from its
publisher's `XHToken/Spark-X2.6-4B-GGUF`, defaulting to `Q8_0`), the one small
model that passed every agent case on an 8 GB card's memory; and, with 18
builds each from `unsloth/`, Qwen3 4B, Gemma 3 4B (reads images), Qwen3 1.7B
and 0.6B. Qwen3 32B, 14B and 8B left on 22 Nov 2026: none passed an agent case
([ADR 0094](../../adr/0094-the-star-goes-to-a-model-that-runs-the-agent.md)).
Six image models. FLUX.2
klein 4B, Z-Image Turbo and ERNIE-Image Turbo, `Q4_0` then `Q8_0`, each a
diffusion GGUF with the text encoder and VAE sd.cpp's docs pair it with, from
their own repos: klein and Z-Image share `unsloth/Qwen3-4B-GGUF`'s `Q4_0`,
ERNIE takes Ministral 3 3B, and each takes its own VAE. LongCat-Image, `Q4_0`
then `Q8_0` from the `comfy/` folder of `vantagewithai/LongCat-Image-GGUF`,
runs with unsloth's Qwen2.5-VL-7B `Q4_0` and Z-Image's VAE, at the card's 50
steps. Then Stable Diffusion
1.5 and XL, one self-contained `Q4_0` file each from `kostakoff/*-GGUF`, the
same files and hashes the hard-coded list they replace downloaded. That list's
SDXL Turbo is not curated: its licence, `sai-nc-community`, fails the licence
rule ([Authoring](#authoring)). Two video models, sd.cpp's too: Wan2.1 T2V 1.3B
(`Q8_0` then `Q4_0`, from a repo holding only it, whose GGUF sd.cpp's docs do
not cite) leads while no clip is measured, then Wan2.2 TI2V 5B (`Q4_0` then
`Q8_0`, from `QuantStack`); both run with `city96/umt5-xxl-encoder-gguf`'s
`Q4_K_M` and each with its own Wan VAE. No image or video build is validated
yet. Three audio models, one file per build from their folders of
`audio-cpp/audio.cpp-gguf`: Kokoro 82M (`Q8_0`, then `BF16`), Supertonic 3 (`F16`,
then `orig`; its `q8_0` file is the `orig` file under another name) and KittenTTS
Mini 0.8 (`orig`). One speech recogniser from the same repo, Nemotron 3.5 ASR
Streaming 0.6B (`Q8_0` alone, 930.6 MB), listed for 26 languages, measured at
1,776 MiB on its first request and transcribing 28 s windows
([proposal](../../proposals/local-speech-to-text.md#measurements)); its licence,
OpenMDW-1.1, is `other` on the card. Then Canary 180M Flash (`Q8_0` alone,
249.5 MB), the light one for English, listed for English, German and French,
measured at 783 MiB on its first request on an Apple M2; it cannot detect the
language, and its licence is CC-BY-4.0. Spanish is in its family but not
listed: v0.8.2 drops every "ñ" it writes. Only the three voice defaults and
the two recognisers' `Q8_0` are validated, each run on audio.cpp v0.8.2. Each engine's catalog offers its own entries and skips the rest. `LocalManifest` rejects a wrong version, a repeated id or
quantization, an unpinned or unhashed file, a build without weights or with two
projectors, an entry no bundled engine runs, and any field it does not declare. A manifest that fails is replaced
at startup by an empty one, so downloaded models and search still work.

## Authoring

`scripts/refresh_local_manifest.py`, run by hand; never in CI, at packaging or
on a request path. `--only ID …` refreshes the named entries and keeps every other
one exactly as written, so adding a model does not re-pin the rest. `local_manifest/entries.py` is the hand-authored input:
which models, in which order, from which repo, and, only where a measurement
says so, the build to default to (`default_quantization`); `VALIDATED`, one in each
engine's `refresh.py`, is the other. For each repo the script reads the
commit sha, the file listing at that commit (sizes and `lfs.oid` hashes) and the
repo's `params` file, then the default build's header and its projector's header
over HTTP range requests. No weights are downloaded. Each engine reads its own
entries: `local_manifest/llamacpp/`, `local_manifest/sdcpp/`,
`local_manifest/audiocpp/` and `local_manifest/onnxruntime/` each hold a
`refresh.py` (the network) and an `assemble.py` (pure, the written entry).

- **An image entry's evidence comes from its tensors**, the only thing an sd.cpp
  file reliably states, and what a person reviews comes from the entry: the
  builds to pin, most preferred first, and the repo folder they sit in where
  the repo holds more than one conversion; the companions, each a VAE, text encoder
  or projector named by its repo and path and pinned at that repo's commit, with
  the vendor as `upstream_repo` where the repo is a copy; the `image` defaults,
  each with the source it was read from, or for a video model (`VideoEntry`)
  the `video` ones: the tasks it takes, its size, frames and rate, and its
  sampling; and sd-server's `run.args`. Only what
  the card, report or sd.cpp's docs state is filled; the rest is left to
  sd-server's defaults. It refuses a companion its repo no longer lists.
- **An audio entry's evidence is its family**, read from the default build's first
  64 KiB: audio.cpp writes it before the files it embeds, which make Kokoro's
  header 38.6 MB and Supertonic's 57 MB. The entry names the model's folder in
  the shared repo, its builds most preferred first, and the reviewed `audio`
  block, or a recogniser's `transcription` one. The shared repo is tagged
  `text-to-speech`, so Nemotron's evidence carries that tag too; its family,
  read first, is what types it.
- **An embedder entry pins the weights it names with the repo's tokenizer**, and
  the reviewed `embedding` block: the ranking weight the retrieval eval measured
  for that model, and for a build converted by someone else, how close its
  vectors are to the original's. The schema refuses a build under 0.99 mean or
  0.98 minimum cosine. A file kept in git rather than LFS lists no sha256, so the
  refresh downloads and hashes it when it is small; a tokenizer is.
- **It pins every chat build in the quantization preference order**
  ([`builds/choice/preference.py`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/llamacpp/builds/choice/preference.py)),
  and nothing outside it: no imatrix files, drafters, big endian builds, or
  quantizations such as `TQ1_0` that the order does not rank.
- **It refuses a model whose licence does not allow commercial use** with no
  revenue cap, registration, membership or excluded territory, before it reads
  anything: every entry's licence tag must be on the reviewed allowlist in
  [`local_manifest/licence.py`](../../../surfsense_local/backend/scripts/local_manifest/licence.py).
  An OpenRAIL or Gemma licence passes, since its use restrictions pass on to the
  user rather than limit commercial use. A custom licence, tagged `other` on
  Hugging Face, is listed by its card's `license_name`, with the clause that
  passes it quoted beside it, as `openmdw-1.1` is. `cc-by-4.0` passes because it
  allows any use, even commercial, with credit, and the app downloads the file
  from its repo rather than redistributing it. A unit test holds the committed
  manifest to the same rule, so a hand edit cannot slip one in.
- **It refuses to write** a build without a hash or size, a projector that does not
  see images or is not as wide as the model, and a refresh that drops a model or
  a build, listing what would go, unless it is rerun with `--accept-loss`.
- **`VALIDATED`**, one in each engine's `refresh.py`, names builds somebody ran,
  with the runtime build they ran it on: a chat build downloaded, chatted with
  and its citations confirmed to resolve. llama.cpp's and sd.cpp's are empty;
  audio.cpp's names the three default voice builds and Nemotron's `Q8_0`.

The script's assembly is tested over recorded input, with no network
([`test_local_manifest.py`](../../../surfsense_local/backend/tests/unit/scripts/test_local_manifest.py),
[`test_local_manifest_sdcpp.py`](../../../surfsense_local/backend/tests/unit/scripts/test_local_manifest_sdcpp.py),
[`test_local_manifest_audiocpp.py`](../../../surfsense_local/backend/tests/unit/scripts/test_local_manifest_audiocpp.py),
[`test_local_manifest_onnxruntime.py`](../../../surfsense_local/backend/tests/unit/scripts/test_local_manifest_onnxruntime.py)).

## Which files make a build

llama.cpp's [`builds/in_repo.py`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/llamacpp/builds/in_repo.py)
turns a listing into builds, for the refresh script and for search alike, so a
curated repo and a searched one never disagree about which file is the model and
which is its projector:

- Imatrix files, drafters (`mtp`, `draft`, `dflash`, `eagle`, in a name or a
  folder) and big endian builds are not builds.
- A split build is every part, listed in order, or nothing when a part is missing.
- Weights at the root and in folders named after a quantization (`BF16/`) count;
  any other folder (`distilled/`) does not. The root wins a quantization both hold.
- `preferred_projector()` picks the repo's projector by name (F16, then BF16, F32,
  Q8_0) and every build carries it, so its bytes count toward the footprint.

## Which build a row shows

For each curated chat model, in llama.cpp's [`builds/choice/`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/llamacpp/builds/choice/):

1. **The default**, blind to hardware: the build the entry names as
   `default_quantization`, else the first build in the preference order:
   `Q8_0` for Spark-X2.6-4B, whose `Q4_K_M` passed half the agent cases its
   `Q8_0` passed, and `UD-Q4_K_XL` for every other shipped chat model.
2. **The recommended build** on this machine: the default when its speed tier is
   `FULL` or `LIGHT_SPILL`, else the largest smaller build that is, never one
   above the default and never one below four bits (`RECOMMENDABLE`). Else none.
   Without a graphics card a build also has to be 3 GiB or smaller
   (`fit.quick_here`). For a model the capability list says runs the agent on
   this computer, on a graphics card or Apple's unified memory, the largest
   such build that `plan_load` keeps resident at the agent's 32,768-token
   window comes first: a 6 GB card gets a smaller build at the agent's window
   before the default at a window too short for it.

[`lead_build.py`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/llamacpp/rows/lead_build.py)
then names the build each row leads with, which is what its Download fetches, and
why: `in_use`, then `installed`, then `recommended`, then `fits_slower` (the
largest four bit or better build that installs), then `nothing_fits` (the default,
when no build of four bits or more installs, to say how big the model is). A
searched row leads with nothing; it lists every build.

An image row, in sd.cpp's
[`lead_build.py`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/sdcpp/rows/lead_build.py),
leads with the build in use, then an installed one, then its default (`default`,
the first the entry pins). With no fit there is nothing to recommend or to fall
back from. A build is installed while every one of its files is on disk: when
the images folder's `installs.json` names its repo and quantization and every
file it records is there, or when each file is where its `landing` puts it. A
build missing one file offers Download, which fetches only what is missing, and
sd-server is never started on it. Each build carries `download_bytes`, what
Download would fetch, less the files another model already brought, and the
screen states that size until the build is on disk.

An audio row leads the same way, with the first build its entry pins as the
default. Its builds are installed only by the record: the audio folder's
`installs.json` must name the build's own file, still on disk. All four audio
models share one repo, and Supertonic and Kitten both have an `orig` build, so a
repo and a label would mark the wrong model installed. audio.cpp fills two
slots, so its rows lead as in use by every name chosen for either: the voice
podcasts use and the speech model each lead their own row.

**The star** goes to the first curated model, in manifest order, whose
recommended build carries the agent here (step 2), else to the first with a
recommended build, so a machine short of the preferred model's default gets a
smaller build of it before a smaller model, and a machine that can run Agentic
chats is never steered to a model that only answers in Basic. Without a
graphics card no model carries the agent, and the star is a quick model for
Basic ([ADR 0094](../../adr/0094-the-star-goes-to-a-model-that-runs-the-agent.md)).
A model gains the agent preference only by a row in the capability list that
holds for a local copy, never by its size or its template. Curated rows sort by the fit of the
build they lead with, then by manifest position: a refused 32B at the top of a
small machine's screen is the one thing a model chooser must not do.

## Badges

A badge is a warning, shown only when there is something to warn about
([`fit.md`](fit.md#badges)): nothing for a build that runs fully or spills a
little, "Reduced speed" in amber for a heavier spill, "Won't fit" in red. The
tiers a build can be recommended at are exactly the tiers with no badge, so a
recommended build never warns. A row can still show both: the star sits beside
the build the row leads with, which is the one in use or installed before the
recommended one. A light spill is described quietly in the reason line instead.

## What a model is, and whether it can run here

[`classifier.py`](../../../surfsense_local/backend/modules/llm/catalog/local/classifier.py)
turns an architecture and a pipeline tag into a type. It names what is not a chat
model and calls everything else `TEXT_GEN`, because llama.cpp gains
architectures faster than any list is updated: embedders, rerankers, speech
recognisers, labellers, OCR, drafters and projectors are known and typeless,
except embedders, which are `EMBEDDING`, a type onnxruntime runs and no slot holds;
diffusion architectures are `IMAGE_GEN`, video `VIDEO_GEN`, text to speech
`AUDIO_GEN`, audio.cpp's voice families among them (`kokoro_tts`, `supertonic`,
`kitten_tts`). A curated recogniser's family, `nemotron_asr` or `canary_asr`, is
`SPEECH_TO_TEXT`, with the speech recognisers' sentence and code; other
recognisers stay typeless until one is curated. Every audio.cpp file declares `general.architecture = audiocpp`,
speech recognisers included, so that name alone has its own typeless group,
"This model runs on audio.cpp. SurfSense runs only the voices in its list.", even
beside a text-to-speech tag. The tag only refuses or refines, never admits, and the tags that
mean chat are never keys. An unreadable header fails open to `TEXT_GEN`, marked
approximate. Each group keeps its own sentence, which becomes a row's reason for
not running here. A row is runnable when the engine that offered it is the one
the registry gives its type: sd.cpp's image rows run, while the same image model
found through llama.cpp's search does not, and keeps its sentence.

Each group also has a code, a `NotRunnableCode`, which the row carries as
`not_runnable_code` beside `not_runnable_reason`. The renderer shows its own
line for a code it knows, in the interface language, and the English sentence
otherwise
([`not-runnable-text.ts`](../../../surfsense_local/frontend/src/features/models/local/chat/not-runnable-text.ts), [localization](../localization.md#backend-text)).
A row that no group refuses says "SurfSense cannot run this model." under the
code `unsupported`. A Hugging Face embedder repo that fails its check words the
refusal itself and carries that check's own code, a `NotAnEmbedderCode`, never
the embedding group's ([embedding](../embedding.md#hugging-face)).

A diffusion GGUF from sd.cpp's converter carries no metadata at all, not even
`general.architecture`, so the sd.cpp slice reads its architecture from tensor
names, as sd.cpp does
([`engines/sdcpp/evidence.py`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/sdcpp/evidence.py)):
a second text encoder (`conditioner.embedders.1.`, or `cond_stage_model.1.` from the converter SDXL Turbo's file came from) is `sdxl`, an SD 1 text
encoder (`cond_stage_model.transformer.text_model.`) is `sd1`. The newer
families are named by the one tensor sd.cpp's `get_sd_version` dispatches each
on, bare in a standalone file and under `model.diffusion_model.` once sd.cpp
loads it: `double_stream_modulation_img.lin.weight` is `flux2`,
`cap_embedder.0.weight` is `z_image` and `layers.0.adaLN_sa_ln.weight` is
`ernie_image`, and `blocks.0.cross_attn.norm_k.weight` is `wan`, the one video
family, which the classifier makes `VIDEO_GEN`. LongCat is FLUX-shaped, and is
told from FLUX.1 as sd.cpp tells it: `double_blocks` with a `txt_in.weight`
3584 wide, Qwen2.5-VL-7B's hidden size where FLUX.1's T5 gives 4096. Its file
declares `flux`. Unsloth's ERNIE file declares
`general.architecture` `wan`, which is why the tensors decide. The refresh script writes the name into each image
entry's evidence, and sd-server's launch flags follow from it.

An audio.cpp GGUF's family is `audiocpp.model_spec.family`, and its header
embeds the model's voices and vocabulary, tens of megabytes past what the shared
header reader widens to. The audio.cpp slice walks the keys in order and stops at
the family, the seventh key in every curated file
([`engines/audiocpp/evidence.py`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/audiocpp/evidence.py)).
The refresh script writes it into each audio entry's evidence.

## Vision

[`support.py`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/llamacpp/support.py)
reads image support from GGUF keys under llama.cpp's own names: a projector
(`general.type` is `mmproj`, or the older `clip` architecture) with
`clip.has_vision_encoder`, whose `clip.vision.projection_dim` matches the model's
`embedding_length`. A curated build answers from the keys the refresh committed
until it is installed; an installed one, curated or downloaded, from the rule the
preset gives `--mmproj` by (`pairs_projector()`: a projector on disk that reads
images and fits), which is what llama-server's `/models` then reports, so a build
whose projector never landed runs text-only and does not say Vision; a searched
one from the repo's file names until its header is read at install. The screen
says **Vision**, once per row.

- **Pairing is recorded, never guessed.** An install writes `installs.json` in
  the models folder
  ([`installs.py`](../../../surfsense_local/backend/modules/llm/catalog/local/installs.py)),
  naming each model's weights and projector, and saves the projector as
  `mmproj-<model>.gguf` so two vision models never share or overwrite one. A file
  copied in by hand pairs under that name too. A projector merely sitting beside
  a model is never attached to it. When its projection width identifies exactly
  one model in the folder, that model's row says what to rename the projector;
  no match or several matches is reported without guessing. The record is
  written as each file lands, with the files still to come under `pending`, so
  an install cut off between the weights and the projector is a build the
  catalog knows is unfinished: its row keeps offering Download rather than
  reading installed by name and loading as text only, and the retry fetches only
  what is missing.
- **Both halves download, price and load together.** The footprint includes the
  projector, `estimate()` charges it, and the preset names it ([`runtime.md`](runtime.md)).
- **Chat reads the same answer.** The composer offers images for an installed
  model when llama-server lists `image` for it ([`../chat.md`](../chat.md#images)).

## Search

```text
GET /api/models?filter=gguf&search=<q>&sort=downloads&direction=-1&limit=<=50&full=true
GET /api/models/{repo}?expand[]=sha&expand[]=pipeline_tag&expand[]=gated&expand[]=gguf
GET /api/models/{repo}/tree/main?recursive=true
```

Sorted by downloads, the only sort usable as a default; the count is popularity,
never endorsement. A hit is described, not judged: downloads, licence, whether it
is gated, and **Vision** when its file names include a projector, by the same rule
`builds/in_repo.py` uses. `full=true` returns every repo's file names, so this costs no
request of its own. Each hit also carries `quantized_from`, from its
`base_model:quantized:` tag, which the API returns and the row does not show. The
screen searches 300 ms after a query has two characters, and the API keeps each
answer for 300 s.

**Opening a repo reads its listing and no file**, about a second: the summary and
the file tree, fetched together. Every build is listed smallest first with its
exact size and an estimated fit, whose badge is marked `~`, which over-charges
on purpose (the weights plus 15% and a gibibyte, in
[`pricing.py`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/llamacpp/pricing.py))
so it never calls a spill resident. Each build says that this is an estimate
and that the exact check runs before download. The type comes from the repo's tag and
Hugging Face's parsed architecture, ignored when it names a projector, and is
marked approximate. An estimated fit never refuses, because the exact answer
comes before any bytes move. If that check refuses, its reason remains under the
build as well as appearing in the error toast. A repo whose type is not
`TEXT_GEN` gets no install ids, so none of its builds can be downloaded. A
gated repo still lists its builds, but the app has no Hugging Face credential
to fetch them: the screen explains that limitation and the server issues no
install ids.

**Installing a searched build reads it exactly.**
[`exact_check.py`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/llamacpp/search/exact_check.py)
reads the weights' header and the projector's, and drops a projector that does
not see or belongs to another model. llama.cpp's engine then refuses a file that
is not a model, a type the runtime cannot run, or a build too big for the
machine, with the sentence a person reads. A header parses in about 50 ms, because a vocabulary is
counted rather than decoded
([`header_prefix.py`](../../../surfsense_local/backend/modules/llm/gguf/header_prefix.py)).

## Models other apps downloaded

A person who already runs local models has them in another app's folder. The
API finds them there, labels each from its own header, and offers the ones the
bundled llama.cpp can chat with; Use loads the file where it lies, so nothing is
downloaded, copied or moved ([ADR 0093](../../adr/0093-a-gguf-another-app-downloaded-is-used-where-it-lies.md)).
The slice is llama.cpp's [`engines/llamacpp/elsewhere/`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/llamacpp/elsewhere/).

**Where it looks** ([`places.py`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/llamacpp/elsewhere/places.py)): each app's own default,
moved only where the app lets a person move it.

| App | Folder | Read as |
|---|---|---|
| Ollama | `OLLAMA_MODELS`, else `~/.ollama/models`; on Linux also the service install's `/usr/share/ollama/.ollama/models` | manifests naming blobs |
| LM Studio | the folder `~/.lmstudio-home-pointer` names, else `~/.lmstudio`, then `~/.cache/lm-studio` (before 0.3), each with `/models` | `publisher/repo/file.gguf` |
| Hugging Face cache | `HF_HUB_CACHE`, `HUGGINGFACE_HUB_CACHE`, `HF_HOME/hub`, `XDG_CACHE_HOME/huggingface/hub`, else `~/.cache/huggingface/hub` on every system | `models--org--repo/snapshots/<commit>/` |
| llama.cpp | `LLAMA_CACHE` in both layouts, else `~/.cache/llama.cpp`, `~/Library/Caches/llama.cpp` or `%LOCALAPPDATA%/llama.cpp` | flat files, from builds before `-hf` used the hub cache |
| Jan | the `data_folder` its `settings.json` names, else `Jan/data` in the system's app folder: `llamacpp/models/` and the older `models/` | `<model id>/model.gguf` |
| GPT4All | the `modelPath` its `GPT4All.ini` names, else `nomic.ai/GPT4All` in the system's data folder | flat files |
| A folder a person added | as added, four folders down | GGUF files in folders |

KoboldCpp saves a model beside its executable, wherever that was unpacked, so it
is reached by adding that folder. Only folder listings, these apps' own small
settings files and GGUF headers are read; nothing is written there and nothing
is sent. A tree is read at most its place's depth down, never into a hidden or
linked folder, and lists at most 20,000 entries in all, each folder's taken from
the listing before any is held or sorted; the files read before the budget ran
out are kept. A place that does not exist, or
that the system refuses (another user's folder, a confined snap's dot folders),
finds nothing.

**Ollama's store** ([`ollama.py`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/llamacpp/elsewhere/ollama.py)): `manifests/<host>/<namespace>/<model>/<tag>`
is a small JSON document whose `application/vnd.ollama.image.model` layer is the
GGUF, kept in `blobs/` as `sha256-<hex>` with no extension, and whose
`...image.projector` layer is the vision projector Ollama pairs with it. A model
is named as `ollama list` names it: `qwen3:8b`, `ana/mymodel:latest`,
`hf.co/unsloth/Qwen3-8B-GGUF:Q4_K_M`. Two tags of one blob are one model, named
by the tag that is not `latest`.

**The hub cache** ([`hub_cache.py`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/llamacpp/elsewhere/hub_cache.py)): only the commit `refs/main` names is
offered, or, with no ref, every snapshot, newest first, each file once. A
snapshot's file is a symlink into the repo's `blobs/` where the system allows
one and a copy where it does not (Windows without developer mode); either way
it is offered by its snapshot path.

**What is offered** ([`runs_here.py`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/llamacpp/elsewhere/runs_here.py)), on the header's evidence alone, because
these files were not chosen for SurfSense and those apps run formats this
runtime does not:

- the header says it is a model: not a projector, adapter, imatrix or a later
  part of a split. A split build is offered from its first part, sized by all of
  them, and only when every part its header's `split.count` counts is on disk
  under the names llama.cpp finds parts by; a first part saved as `model.gguf`
  is reported, and every part is checked again before Use;
- the classifier makes it a chat model, so an embedder is skipped with its
  group's sentence;
- its architecture is in llama.cpp's own table, the pinned `gguf` package's
  `MODEL_ARCH_NAMES`. This fails closed, unlike a file in the models folder:
  Ollama writes some architectures under names of its own (`gptoss`,
  `qwen25vl`, `mllama`) that this loader cannot build;
- its tensor table holds no projector tensors, the `v.`, `a.` and `mm.` names
  llama.cpp's table gives only `clip`. Ollama's multimodal files keep the vision
  tower inside the model file, and llama.cpp's loader refuses a file holding
  tensors it did not create; a test holds the prefixes against the package;
- its path holds no `#` or `;`, where the preset's parser would cut it
  ([runtime](runtime.md#the-preset-file)).

What fails one of these is counted, with its name, its app and an
`UnusableCode` (`unreadable`, `not_a_model`, `unknown_architecture`,
`vision_inside`, `path`, `missing_parts`) or the classifier's own code. A file
that will not parse or is a companion is passed over without a word, and so is
one whose header holds a value of a type nothing here expected (a part number
that is a word, a file type that is a list): `judge()` never raises, so one
such file costs itself, never the rest of the look. SurfSense's
own models folder is never offered back, and a file reached from two places is
one model, found by the first.

**Its label** ([`labels.py`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/llamacpp/elsewhere/labels.py)) is the name a person recognises: an Ollama tag,
else the file's own name less its build and split (`Qwen3.5-4B-UD-Q4_K_XL.gguf`
is Qwen3.5-4B), as LM Studio and Hugging Face show it. A hash or Jan's
`model.gguf` says nothing, so those take the header's `general.name`, then the
folder's name. The header's name is not the rule because converters fill it
unevenly: one SmolLM2 Instruct file calls itself "Smollm2 135M 8k Lc100K Mix1
Ep2". Parameters are counted from the tensor table; the quantization is the file
name's label, else `general.file_type`'s; the window is
`<architecture>.context_length`. Each row is priced by `price()` like a
downloaded file, its projector counted.

**A projector** goes with a model only on the other app's own evidence: the
layer an Ollama manifest records, or, in a folder holding one repo's files (a
hub snapshot, LM Studio's `publisher/repo`, a Jan model folder), the repo's
projector by `preferred_projector()`'s name rule, as a searched repo's builds
take it, once its header sees images and both headers state the same width.

**Using one** is an install job ([below](#install-jobs)) that records the file
in `elsewhere.json` in the models folder
([`record.py`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/llamacpp/elsewhere/record.py)):
the runtime's name for it, its path, every part, its projector, its app and its
name. The record is kept apart from `installs.json`, since every file that one
names is SurfSense's to delete and none this one names ever is. Every change
reads it, changes it and writes it back under one lock, because the routes run
in threads beside the install job, and each write goes through a temporary file
of its own. The runtime's
name starts with whose file it is (`ollama-qwen3-8b`, `lmstudio-Qwen3-8B-Q4_K_M`,
`hf-`, `jan-`, `gpt4all-`, and `local-` for a picked file), keeps only
`[A-Za-z0-9._-]`, adds the quantization unless the name already holds it or an
Ollama tag settles it, and takes `-2` before it would meet another record or a
file in the models folder. The same file used again keeps its name. From then on
the model is one of the folder's: `installed()` reads each recorded file again
from its header ([`in_place.py`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/llamacpp/elsewhere/in_place.py)), the preset names it where it
lies, and its row, `origin: "elsewhere"` with `found_in` (the app, the path, its
source, the architecture, parameters and quantization), is listed under This
computer. A curated row never claims it, even by file name, so removing it can
never read as deleting a build. A recorded file that went away, or stopped being
one the runtime can chat with, leaves the preset at the next rewrite and keeps
its record.

**Removing one** forgets the record and rewrites the preset
(`LlamaCppEngine.stop_using()`); `DELETE /llm/models/{name}` takes that path
before any file is touched, so another app's file is never unlinked.

**Looking** happens when a screen asks for the list, never on a timer. The
record also holds `look`, on by default, and the folders a person added. With
`look` off only the added folders are read; added folders and picked files are
the person's own act. Each header is read once per process for a path, size and
modification time, so asking again is a folder listing: on this machine's real
folders a first look took 0.4 s and the next 11 ms. The Docker image reads
nothing outside its folders (`this_computer()` in
[`dependencies.py`](../../../surfsense_local/backend/modules/llm/catalog/local/dependencies.py)
answers None there): its browser cannot name a path on the server, and the
container holds no other app's folder. The admin policy does not govern this:
it governs what leaves the computer, and this sends nothing.

**A file somewhere else** is picked with the system's own dialog: Electron's
`models:pick` opens it for a `.gguf` file or a folder and hands back only the
path chosen ([`model-pick-ipc.ts`](../../../surfsense_local/electron/src/main/model-pick/model-pick-ipc.ts)). A file is judged as the scan
judges one, with the projectors beside it, and comes back as a row to use; a
folder is added to the record and read from then on. Either refuses with the
reason's code: one the scan would skip, `not_found`, or `in_models_folder`. A
file used in place that no look reaches, such as a picked one, still heads the
list.

## Install ids

`POST /llm/installs` takes `{"catalog_id": "...", "select": true}`, and
optionally the `model_type` that `select` fills, the engine's first type when
absent, so a speech model's download installs straight into `speech_to_text`. Nothing
else: no repo, file, URL, path or quantization, so the renderer cannot name an
arbitrary download. A curated build's id is minted once per process and keyed on
its repo and weights path; a searched build's is a ticket holding the whole build
and the repo's tag, kept for 300 s, the window the screen's search cache uses.
A found model's id is minted once per process for its path, like a curated
build's, and resolves to the file as last read. All three fail the same way:
`422 catalog id is stale or unknown; refresh the catalog`.

## Install jobs

An install is a job the API owns, not a request: `POST /llm/installs` answers
`202` with the job and returns, and the job runs on in the API whatever the
renderer does. A job carries its `id`, `catalog_id`, a `label` the screens show
(the row's name and build, or a searched repo's), the `model_types` its model
can fill (the row's `selectable_for`; a searched build fills `text_gen`),
`select`, `model_type`, and its latest `event`, one of the frames below. It ends
on `complete`, `error` or `cancelled`, and a finished job stays listed for 60 s,
so a screen that reconnects still learns how it ended
([`install_jobs/`](../../../surfsense_local/backend/modules/llm/catalog/local/install_jobs/)).

`GET /llm/installs/events` is NDJSON, `{"jobs": [...]}` per line: the whole list
at once, again on every change, and every 15 s even when nothing changed. Each
frame is complete, so a screen that missed one needs nothing replayed.
`DELETE /llm/installs/{id}` cancels a running or waiting job.

The renderer holds one copy: a query only that feed writes, opened once for the
app ([`installs/`](../../../surfsense_local/frontend/src/features/models/local/installs/)).
It toasts the end of a job it saw running, and refreshes the model queries when
one completes, whether or not Settings is open.

Event types:

```text
queued       "Waiting for the download ahead of it"   only while another install runs; it starts when that one ends
starting     "Checking the model"              every install; only a searched build's headers are read
error        the reason, and the job ends      when the exact check, a curated build's fit, or the disk refuses
starting     "Preparing download"
downloading  completed / total, repeated       across every file of the build
verifying    "Checking the model"              each file with a hash was checked as it landed
preparing    "Preparing the model runtime"     preset rewritten, waiting for the router
preparing    "Loading the model", progress     the router loading it, repeated; "Loading image
                                               support" or "Loading the draft model" for those stages
selecting    "Selecting model"                 only when select is true
complete     "Model is ready"
             or "Downloaded. It becomes available once the runtime restarts."
error        "This model is no longer available where SurfSense expects it."
                                               a pinned file answers 401 (its repo was deleted, gated or made private), or 403 or 404 (the file or revision is gone)
error        "The downloaded file did not match the expected one. Retry the download."
                                               a file's sha256 is not the one it was pinned to
error        "The model could not be installed. Retry the download."
cancelled    "Installation cancelled"          DELETE reached it, running or waiting
```

Each frame also carries a `code` naming what its `message` says, from `InstallCode`
([`install/codes.py`](../../../surfsense_local/backend/modules/llm/catalog/local/install/codes.py)):
the renderer shows its own line for a code it knows, in the interface language,
and the frame's English `message` for one it does not
([`install-text.ts`](../../../surfsense_local/frontend/src/features/models/local/installs/install-text.ts), [localization](../localization.md#backend-text)).
A refusal for disk space is `not_enough_disk` with `needed_bytes` and
`free_bytes` raw, so each language formats the sizes itself. While the drive of
a [moved models folder](../storage-location.md) is away, every install is refused
with `model_storage_unavailable`. A searched file of
a type the runtime cannot run is refused with the classifier's sentence and its
`NotRunnableCode`, as a row is, so the toast is worded like a row's reason. A
Hugging Face embedder that fails its search check is `retrieval_check_failed`
with `found` and `asked`, the answers it ranked first and how many it was asked.

The API fetches each file of the build from
`https://huggingface.co/{repo}/resolve/{revision}/{path}` into the models folder
itself, verifying every file against its sha256 (a searched file whose listing
gives no LFS hash goes unchecked): an in-process fetch is the only place
`egress.require()` can hold. Each file lands as a `.part` and is renamed
only when whole and verified, a cancelled download resumes with a `Range`
request, and a file already where it lands with its pinned hash is not fetched
again. One install runs at a time: a second job starts as `queued` and waits
rather than failing, so a model chosen while another downloads still comes.
A model used in place takes none of the download's steps and asks about no
host: its job reads the file again, refuses one gone (`file_gone`) or too big
for the machine, records it, and goes straight to preparing the runtime. A
curated chat build is priced first, from the shape its entry commits and
through the same estimate its row shows, and one that is `TOO_BIG` here ends the
job with the refusal a searched build gets; a build that only spills installs
with no confirmation, as the screen's own rule says. Before any byte moves, the
files not yet on disk, less what their `.part`s already hold, plus 1 GiB must
fit in the disk's free space, or the job ends with how much room the download
needs.
Then the install record is written,
`reprice()` rewrites the preset, the job waits for the router to list the
model and forwards its load progress, and with `select` the model becomes the
`text_gen` selection ([`runtime.md`](runtime.md)).

An image build takes the same steps into the images folder, with its record in
that folder's `installs.json`. Its weights keep their own name; every other file
lands once in the folder's `shared/`, as `<first 12 hex of its sha256>-<name>`,
since several models use the same VAE or text encoder and two different files
can share a name. The record lists them as `companions`. It skips both
`preparing` phases: sd-server takes its model at launch, so there is no router to
restart and nothing to warm. With `select` it becomes the `image_gen`
selection, and Electron starts sd-server on it when a Studio job needs it
([`../studio.md`](../studio.md)).

An audio build takes the same steps into the audio folder, with its record in
that folder's `installs.json`, and skips both `preparing` phases too. The install
rewrites `server.json`, which names every installed audio model with its family
and path; Electron restarts audio.cpp's server when the file changes, and a model
loads on its first request, so there is nothing to wait for. Its watcher skips
polls while that restart is pending, as the
[preset's](runtime.md) does, and catches a later rewrite on the next one. A Kitten entry also
carries the staged eSpeak-ng as `session_options`
(`kitten_tts.espeak_library_path` and `kitten_tts.espeak_data_path`): audio.cpp's
Kitten reads eSpeak only from there, not from the server's environment as Kokoro
does, and without it looks for a system eSpeak most computers lack. Electron
hands the API those paths as `SURFSENSE_LOCAL_AUDIO_ESPEAK_LIBRARY` and
`SURFSENSE_LOCAL_AUDIO_ESPEAK_DATA`, the same ones it gives the server.

A recogniser lands in the same folder and is named in `transcription.json`
instead, which Electron starts the second, speech recognition server from
([packaging](../packaging.md)): `lazy_load`, then per installed recogniser its
`id`, `family`, `path`, `task: "asr"`, `mode: "offline"` and the entry's
`request_options` as `default_request_options`, which the server merges under
every request, since its multipart routes take no options; Nemotron's,
`keep_language_tags`, makes the text carry the detected locale. The file is
written only when its bytes change, so an API start, a voice install or a
delete never restarts that server and cuts off a transcription; it is gone when
no recogniser is installed. A recogniser's install leaves `server.json` alone,
which a podcast may be voicing from
([`transcription_config.py`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/audiocpp/audio_folder/transcription_config.py)).
With `select`, a voice model becomes the `audio_gen` selection and a recogniser
the `speech_to_text` one.

Deleting a model removes every file its install record names that no other
installed build's record still names, every part of a split build and its
projector included, and forgets it: a shared VAE or text encoder goes with the
last model that uses it, worked out from the records at delete time. A file with no record, one copied
in by hand, loses only `<id>.gguf` and `mmproj-<id>.gguf`. `DELETE /llm/models/{name}`
finds the name in any engine's folder, and clears the selection of that engine's
type that named it. Deleting an audio model rewrites `server.json` and
`transcription.json`; deleting the last of a kind removes its file, since the
server refuses an empty model list, and Electron stops that server. At startup
`warm()` writes both from the install records, so a stale or missing file heals.

The files go before the record. Windows refuses to delete a file a server still
has open, so there deleting the model in use can fail at the file. The API then
keeps the record, makes that server let go, and answers 409 asking for the
delete again in a few seconds. What lets go differs by server:

- **sd-server** runs from the image selection, so the API clears the slots that
  named the model and Electron stops the server on its next poll.
- **audiocpp_server** is restarted only when its config is rewritten, so the
  API rewrites it unchanged: `server.json` for a voice model, and
  `transcription.json`, whose bytes have not changed, for a recogniser. The new
  server opens a model on its first request.
- **llama-server** never unloads a model on its own and is restarted only by a
  changed preset, so the API asks the router to unload the model.
- **The embedding encoder** is not a server: ONNX Runtime holds a model's files
  open inside the API process for as long as its session is cached, including
  the one the checks on a Hugging Face pick loaded. The API drops the encoder's
  cached sessions. The worker has a cache of its own that this does not reach,
  but it embeds only with the active embedder, which cannot be deleted.

The audio and chat selections stay until the delete works. A delete that removed
only some files of a build is finished by repeating it.

**Image models the hard-coded list downloaded** were saved as `sd15-q4_0.gguf`,
`sdxl-base-q4_0.gguf` and `sdxl-turbo-q4_0.gguf`, each verified against the
sha256 the manifest now pins. At startup `warm()` records each one as its curated
build ([`engines/sdcpp/legacy.py`](../../../surfsense_local/backend/modules/llm/catalog/local/engines/sdcpp/images_folder/legacy.py)),
in place rather than renamed, since sd-server may hold it open, and revision
`0015` renames the selection that named it to the build's id.

## HTTP routes

All under `/llm`, in [`local/router.py`](../../../surfsense_local/backend/modules/llm/catalog/local/router.py);
installs are in [`local/install_jobs/router.py`](../../../surfsense_local/backend/modules/llm/catalog/local/install_jobs/router.py);
delete is in `modules/llm/router.py` beside the selection routes.

| Route | Returns | Network |
|---|---|---|
| `GET /llm/system` | budget, devices, `gpu_status` | none |
| `GET /llm/catalog/local` | budget, `gpu_status`, every local row, `recommended_id` | none |
| `GET /llm/catalog/local/elsewhere` | `available`, `look`, `looked_in` (the apps whose folder exists here), `folders`, the rows, `skipped`, budget, `gpu_status` | none |
| `PUT /llm/catalog/local/elsewhere/look` | the same, after turning looking in other apps' folders on or off | none |
| `POST /llm/catalog/local/elsewhere/file` | `{row}` for a picked file, or `422` with its `code` and sentence | none |
| `POST /llm/catalog/local/elsewhere/folders` | the list, with the folder added; `422` as above | none |
| `DELETE /llm/catalog/local/elsewhere/folders` | the list, with the folder no longer read; its files stay | none |
| `GET /llm/catalog/local/search?q=&limit=` | hits, described not judged | `host:huggingface.co` |
| `GET /llm/catalog/local/search/{repo:path}` | the repo's row: builds with exact sizes and estimated fit | `host:huggingface.co` |
| `POST /llm/installs` | `202` and the job, queued behind any running one | `host:huggingface.co` |
| `GET /llm/installs` | every job, running, waiting, or finished in the last 60 s | none |
| `GET /llm/installs/{id}` | one job | none |
| `GET /llm/installs/events` | NDJSON: every job, now and on each change | none |
| `DELETE /llm/installs/{id}` | `204`; `404` when it is unknown or already over | none |
| `DELETE /llm/models/{model_name:path}` | `ModelDeleteRead`, with `selection_cleared`; `409` for a model the app ships, or the embedder that made the library's vectors | none |

Search, repo reads and downloads share one consent, `host:huggingface.co`
([`../egress.md`](../egress.md)). A destination that is off is a `403` with
`code: egress_disabled`. An unreachable host is a `503` naming `huggingface.co`
on search and repo reads, and the job's generic error during an install.

## On the screen

Settings has one section per model type, **Text gen**, **Image gen**, **Image edit**, **Video**, **Audio** and **Speech recognition** in the nav, each headed **Text generation models**, **Image generation models**, **Image editing models**, **Video generation models**, **Audio generation models** or **Speech recognition models** on its own page.
Each names the model in use at the top, then groups the slot's models by source:
**This computer**, every build on disk, curated or not, with Use (when its type
can fill the slot) or In use and Delete after confirmation; a model used where
another app keeps it says so under its name ("Used where it is, in Ollama"), and
its action is Stop using, whose confirmation says nothing is deleted; then one group per
connected server ([`../connections.md`](../connections.md)). **Add model** opens
one page with both ways in, laid out alike, no card or border around either:
**Use a server**, collapsed to a Connect button until opened, then **Use your
ChatGPT plan** where a plan fills the slot ([ChatGPT subscription](../chatgpt-subscription.md#frontend)),
both short, then **On this computer**, the catalog below. Both sections read the
one `GET /llm/catalog/local`: chat takes llama.cpp's rows, image and image
editing and video take sd.cpp's that can fill their slot (`selectable_for`), and audio
takes only audio.cpp's voice models, the rows with `voicing`, each curated model with its size and a
Download. Once a chat or image model is on disk its row offers Delete after
confirmation, the same as **This computer**'s list; an audio row reads
Downloaded. An audio row reads on one line: its build, its size, the memory it
takes while voicing, its voice count and its languages, counted, or named when
there is one ("orig · 302 MB · 1.9 GB while voicing · 8 voices · English"), from
the row's `voicing`. The catalog carries sd.cpp's rows only when the API has an
images folder, and audio.cpp's only when it has an audio folder, which Electron
hands it only when that server is staged, in dev or packaged
([`../packaging.md`](../packaging.md)); otherwise that section's part of the
page says those models cannot run on this computer, and the layout stays the
same.

The chat catalog, from the top:

- **A hardware line**, on first paint, with no scan and no button.
- **Already on this computer**: the models other apps downloaded
  ([`elsewhere/`](../../../surfsense_local/frontend/src/features/models/local/elsewhere/)), with
  the switch for looking in other apps' folders and the added folders, each with
  a button that stops reading it. Each row names the model, the app whose folder
  it is in, its build, size, parameters and window, its fit badge and **Vision**,
  and Use, whose one job records the file, loads it and selects it. A line names
  the apps whose folders were read and says files are used where they are, never
  changed, and that nothing leaves the computer. **Choose a file…** and **Add a
  folder…** open the system's dialog, only in the app; what was found and cannot
  run is counted below the list, each with why on request.
- **A runtime notice**, only while `GET /llm/providers` reports llama.cpp
  unhealthy, asked again every 15 s and when the window comes back: said once,
  above the rows, never per row. Download stays offered, because an install
  still downloads while the runtime is down and ends with an honest message
  ([`runtime.md`](runtime.md#failure-behavior)); the notice says so and that a
  restart of SurfSense starts the runtime. The audio page reads no server
  state; the image page asks for sd-server's, as its section below says.
- **Tested by SurfSense**: the curated rows, grouped by family. Each shows the
  star when it is the one for this computer, its name, a badge only when it warns,
  **Vision** when it reads images, the build it leads with and its size, and one
  action. "N other builds" opens the rest, each with its badge, size and action.
- **All models**: the search, its own box because what the user types goes to a
  third party. Focusing it raises the egress question once per visit when
  `host:huggingface.co` is off. Results scroll inside their own capped-height
  list rather than lengthening the page, the same as a server's model list
  ([`../connections.md`](../connections.md)).

Onboarding's chat step leads its **On this computer** list with the same
section, and leaves models used in place out of the list below it, so each shows
once. On a computer with nothing found it shows only "Already have a GGUF model
on this computer?" beside the two pick buttons, and nothing at all in the Docker
image.

Rules the screen holds:

- The install button names the phase ("Waiting…", "Starting…", "Downloading…",
  "Verifying…", "Preparing…", "Selecting…"), and the progress bar and Cancel sit under the build being
  installed, curated or searched. "Other builds" stays open while one of its
  builds installs.
- A download blocks nothing but itself: every other Download stays enabled and
  queues behind it, reading "Waiting…". Delete is off while any job runs, since
  the API refuses one then.
- Reduced speed installs like any other build, with no confirmation. Only a
  refusal blocks.
- Install errors show as a toast; a searched build also keeps the exact check's
  refusal under its own row for the job's 60-second retention window.
- An install belongs to the API, not the page that started it: leaving the
  Add model page, closing Settings or reloading does not cancel it. Each
  section's list shows the jobs whose model can fill its slot, wherever they
  were started, until they end: a video download shows under Video and nowhere
  else, and FLUX.2 klein under both Image and Image editing.
- The image section uses the same cards, install states and progress as chat;
  it only downloads without selecting, so a model is chosen with Use once it is
  on disk. Every downloaded model has Delete, the one in use included: the API
  clears every slot that named it, and Electron stops sd-server on its next poll.
  The row in use says what its server is doing, from `GET
  /llm/image/local/state?model_type=…`: it starts when Studio needs it, or it is
  running. The route also answers `missing` when a file the chosen model needs
  is gone; that build is then no longer installed and has no row, and the
  in-use summary names it "Not found on this computer". The route asks
  sd-server's `/sdapi/v1/sd-models` once and never starts it; the screen asks
  every five seconds, and only while a local model fills the slot.
- The image editing section is the image section's parts for `image_edit`: only
  models whose entry names `edit`, each marked In use by the build's
  `selected_for`, which lists the slots that chose it, so FLUX.2 klein in use for
  images still offers Use for editing, with nothing to download.
- The audio section has the same install states, Use, In use and Delete as
  image, and its rows add what voicing takes. Every downloaded model has Delete,
  the one in use included: the API refuses while Studio is generating, otherwise
  it clears the audio slot and rewrites `server.json`, and Electron restarts
  audiocpp_server on its next poll. The voice the app ships is the exception:
  it is part of the install, read in place from the models pack, so it has no
  Delete, and the API refuses one.
- The speech recognition section is local only: no server can fill
  `speech_to_text`, so neither its list nor its Add model page offers one
  (`ModelSlotSettings`' `localOnly`). It takes every row whose
  `selectable_for` names the slot, described by the row's `transcription`, so
  recognisers never reach the Audio page, which drops rows without `voicing`.
  A row reads its build, its size, and "Detects the language" when it does
  ("Q8_0 · 931 MB · Detects the language"), then its languages, counted, which
  open to their names in the interface's language, alphabetically
  (`Intl.DisplayNames`). A download installs with `select: true`: one speech
  model serves recordings and voice input, so downloading one is choosing it.
  Under the model in use, **Spoken language** reads and writes
  `/llm/selection/speech_to_text/language`: "Detect automatically", only when
  the model detects the language, then each language it lists.
- The speech set-up popover ([`speech-setup/`](../../../surfsense_local/frontend/src/features/speech-setup/)),
  where speech is needed, for the mic and a recording waiting for a model,
  only asks and hands off: **Set up…** opens this section, which alone offers
  the models, their downloads and their progress. With a speech download under
  way it says how far it got, **Cancel download** stops it, and **Show progress**
  opens this section; once
  the catalog marks a model in use it reads "Speech recognition is ready", with
  **Start talking** where its opener can listen. `useSpeechDownloadPercent()`
  reads that download for the popover, the mic's ring and the mic's tooltip.

## How it is tested

Unit tests in
[`surfsense_local/backend/tests/unit/llm/catalog/local/`](../../../surfsense_local/backend/tests/unit/llm/catalog/local/)
cover the models other apps downloaded (`engines/llamacpp/elsewhere/`: every
place per system, each app's layout over folders built the way it writes them,
the header checks and labels, the record, and a model used in place in the
preset and the catalog), the manifest, builds, the build choice and lead, the classifier, support,
pricing through the catalog (the badge matches the load on every budget shape; a
recommended build never warns), reprice, search against mocked transports, and
the service's installs, install jobs (`test_install_jobs.py`), the audio.cpp slice's evidence and rows, and each
engine's refresh assembly; the routes, audio's `server.json` and
`transcription.json` included (`test_audio_catalog_routes.py`,
`test_speech_catalog_routes.py`), are covered in
[`surfsense_local/backend/tests/integration/llm/`](../../../surfsense_local/backend/tests/integration/llm/), the models other apps downloaded in `test_elsewhere_routes.py`, the feed over a real socket in `test_install_feed.py`,
and the screen in `elsewhere-section.test.tsx`, `download-chat-models.test.tsx`, `install-view.test.tsx`, `install-text.test.ts`, the settings sections' `chat-models-settings.test.tsx`, `image-models-settings.test.tsx`, `audio-models-settings.test.tsx` and `speech-models-settings.test.tsx`, and the speech set-up in `speech-setup-popover.test.tsx`.

## Known gaps

- A model used in place is recorded by its file. When its app replaces the file, as an Ollama pull of a newer tag prunes the old blob, it is missing until chosen again from the new one, and its record stays until it is removed.
- A model used in place never takes a curated entry's sampling, even when its file is a curated build's, because no curated row claims it.
- A picked file in a folder macOS protects (Documents, Downloads, Desktop) may raise the system's own access prompt for the API's process; not measured.

- Only the three voice defaults and Nemotron's `Q8_0` are validated; `validated` is empty on every other build.
- Qwen3.8 27B is a hybrid model (`qwen35`): the fit estimate charges a KV cache on all 65 layers where 16 keep one, about four times too much, and does not size its recurrent state ([runtime](runtime.md)).
- Qwen3.8 27B commits no `sampling`: its repo has no `params` file, so it runs on llama-server's defaults rather than the model card's.
- `template.tools` and `template.reasoning` reach a row's support, which the screen does not show.
- The `audio` block's `chunk_steps` are committed but nothing reads them: short of memory at the default chunk, a podcast refuses rather than stepping down, until a listening test clears the smaller chunks.
- Browsing is still split by source, a catalog on the Add model page and one group per server, not the one list with Source and Capability filters the proposal describes.
- On Windows, audio.cpp loads no model from a folder whose path has a character outside ASCII, which a one-click install's bundled Kokoro and every downloaded voice or recogniser have when the account name does (`C:\Users\José`). Measured on the pinned build on a cp1252 install: a long `path` answers each request with `model path does not exist`, and a short one stops the server at startup, because audio.cpp turns it back into the long path and opens that as UTF-8. So the API writes them long. Electron starts the server by the config's short spelling, so it runs and says why ([runtime](runtime.md#sidecar-flags)). The models need audio.cpp to open paths as wide strings, or a home outside the profile folder.
