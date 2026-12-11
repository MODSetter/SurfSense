import { describe, expect, it } from "vitest"

import { runtimeErrors } from "./runtime-errors"

// What llama-server b11050 printed, measured, when its preset was not UTF-8.
const PARSE_FAILED =
  "12:00:01 [llamacpp] 0.00.185.639 E srv  llama_server: failed to initialize router models: failed to parse server config file: ~\\AppData\\Roaming\\SurfSense\\models\\generation\\models.ini"
const CRASHED = "12:00:01 [llamacpp] crashed (code=1 signal=null)"

describe("runtimeErrors", () => {
  it("keeps a runtime's errors and the supervisor's note, and leaves its other lines", () => {
    expect(
      runtimeErrors([
        "12:00:01 [llamacpp] 0.00.117.477 W srv  llama_server: CORS is set to allow all origins ('*') and no API key is set",
        "12:00:01 [llamacpp] 0.00.120.371 I srv   load_models: Loaded 0 cached model presets",
        PARSE_FAILED,
        CRASHED,
      ])
    ).toEqual([PARSE_FAILED, CRASHED])
  })

  it("leaves out the API's and the workers' own lines, which can name a person's documents", () => {
    expect(
      runtimeErrors([
        "12:00:02 [api] ERROR:    could not read ~/Documents/lease.pdf",
        "12:00:02 [worker-ingest] ValueError: no text on page 3 of lease.pdf",
        "12:00:03 [worker-ingest] crashed (code=1 signal=null)",
      ])
    ).toEqual(["12:00:03 [worker-ingest] crashed (code=1 signal=null)"])
  })

  it("says a failure repeated on every start once, at its newest", () => {
    const again =
      "12:07:44 [llamacpp] 0.00.190.002 E srv  llama_server: failed to initialize router models: failed to parse server config file: ~\\AppData\\Roaming\\SurfSense\\models\\generation\\models.ini"
    const crashedAgain = "12:07:44 [llamacpp] crashed (code=1 signal=null)"

    expect(runtimeErrors([PARSE_FAILED, CRASHED, again, crashedAgain])).toEqual(
      [again, crashedAgain]
    )
  })

  it("reads a runtime's words from before its logger starts, and stable-diffusion.cpp's errors", () => {
    const refused = "12:00:01 [llamacpp] error: invalid argument: --models-max"
    const image =
      "12:00:05 [sdcpp] [ERROR] stable-diffusion.cpp:212  - load model failed"
    const never =
      "12:00:06 [audiocpp] failed to start (spawn audio-server ENOENT)"

    expect(runtimeErrors([refused, image, never])).toEqual([
      refused,
      image,
      never,
    ])
  })

  it("keeps the newest six, oldest first", () => {
    const log = Array.from(
      { length: 9 },
      (_, n) =>
        `12:00:0${n} [llamacpp] 0.00.000.00${n} E srv  load_model: failed ${n}`
    )

    expect(runtimeErrors(log)).toEqual(log.slice(3))
  })

  it("cuts a long line to what a link can carry", () => {
    const long = `12:00:01 [llamacpp] error: ${"x".repeat(500)}`

    const [kept] = runtimeErrors([long])

    expect(kept).toHaveLength(300)
    expect(kept.endsWith("…")).toBe(true)
  })

  it("never cuts an emoji in half", () => {
    const prefix = "12:00:01 [llamacpp] error: "
    // The emoji's first half sits at the last position the cut keeps.
    const long = `${prefix}${"x".repeat(298 - prefix.length)}😀${"y".repeat(50)}`

    const [kept] = runtimeErrors([long])

    expect(kept).toBe(`${prefix}${"x".repeat(298 - prefix.length)}…`)
  })
})
