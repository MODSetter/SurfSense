import { afterEach, describe, expect, it, vi } from "vitest"
import { cleanup, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"

import { render } from "@/test-utils"

import { useRefreshModels } from "../../models-query"
import { useLocalAudioCatalog } from "../audio/use-local-audio-catalog"
import type { LocalBuild, LocalRow, ModelCatalog } from "../chat/api"
import { useLocalChatCatalog } from "../chat/use-local-chat-catalog"
import { useLocalImageCatalog } from "../image/use-local-image-catalog"
import { useLocalSpeechCatalog } from "../transcription/use-local-speech-catalog"

const build = (overrides: Partial<LocalBuild> = {}): LocalBuild => ({
  catalog_id: "opaque",
  quantization: "Q4_0",
  footprint_bytes: 1_000_000_000,
  files: [],
  fit: null,
  badge: null,
  can_install: true,
  installed_as: null,
  selected: false,
  recommended: false,
  reads_images: false,
  projector_checked: false,
  bundled: false,
  ...overrides,
})

const row = (overrides: Partial<LocalRow>): LocalRow => ({
  id: "model",
  source: "local",
  origin: "curated",
  name: "Model",
  family: "Family",
  types: [],
  known: true,
  approximate: false,
  selectable_for: [],
  support: { context: null, reads_images: false, tools: null, reasoning: null },
  runnable: true,
  not_runnable_reason: null,
  builds: [build()],
  default_quantization: "Q4_0",
  recommended: false,
  engine: "llamacpp",
  lead: { quantization: "Q4_0", why: "default" },
  ...overrides,
})

const catalog: ModelCatalog = {
  budget: {
    device_total_bytes: 16_000_000_000,
    device_free_bytes: 14_000_000_000,
    usable_vram_bytes: 12_900_000_000,
    fit_reserve_bytes: 1_073_741_824,
    ram_available_bytes: 16_000_000_000,
    uma: true,
    has_gpu: true,
  },
  gpu_status: "present",
  recommended_id: null,
  rows: [
    row({
      id: "qwen",
      name: "Qwen",
      types: ["text_gen"],
      selectable_for: ["text_gen"],
    }),
    row({
      id: "klein",
      name: "FLUX.2 klein",
      engine: "sdcpp",
      types: ["image_gen", "image_edit"],
      selectable_for: ["image_gen", "image_edit"],
    }),
    row({
      id: "kokoro",
      name: "Kokoro",
      engine: "audiocpp",
      types: ["audio_gen"],
      selectable_for: ["audio_gen"],
      voicing: { peak_mb: 300, voice_count: 2, languages: ["en"] },
    }),
    row({
      id: "whisper",
      name: "Whisper",
      engine: "audiocpp",
      types: ["speech_to_text"],
      selectable_for: ["speech_to_text"],
      transcription: {
        peak_mb: 400,
        window_s: 30,
        detects_language: true,
        languages: ["en"],
      },
    }),
  ],
}

/** Every slot's view of this computer's models, on screen at once. */
function EverySlot() {
  const refresh = useRefreshModels()
  const chat = useLocalChatCatalog()
  const image = useLocalImageCatalog("image_gen")
  const edit = useLocalImageCatalog("image_edit")
  const audio = useLocalAudioCatalog()
  const speech = useLocalSpeechCatalog()
  return (
    <>
      <p>chat {chat.data?.rows.length ?? "-"}</p>
      <p>image {image.data?.map((r) => r.name).join() ?? "-"}</p>
      <p>edit {edit.data?.map((r) => r.name).join() ?? "-"}</p>
      <p>audio {audio.data?.models.map((m) => m.label).join() ?? "-"}</p>
      <p>speech {speech.data?.map((m) => m.label).join() ?? "-"}</p>
      <button type="button" onClick={() => void refresh()}>
        Refresh
      </button>
    </>
  )
}

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

describe("this computer's model catalog", () => {
  it("is asked for once, however many slots show it", async () => {
    const fetchMock = vi.fn(async () => Response.json(catalog))
    vi.stubGlobal("fetch", fetchMock)
    const user = userEvent.setup()

    render(<EverySlot />)

    await screen.findByText("chat 4")
    screen.getByText("image FLUX.2 klein")
    screen.getByText("edit FLUX.2 klein")
    screen.getByText("audio Kokoro")
    screen.getByText("speech Whisper")
    expect(fetchMock).toHaveBeenCalledTimes(1)

    await user.click(screen.getByRole("button", { name: "Refresh" }))
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2))
    // Let any straggling refetch land before counting again.
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })
})
