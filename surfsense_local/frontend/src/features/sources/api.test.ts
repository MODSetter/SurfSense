import { describe, expect, it } from "vitest"

import { isSupportedSourceFile, isVideoDocument } from "./api"

const file = (name: string) => new File(["bytes"], name)

describe("what the picker accepts", () => {
  it("accepts the three video suffixes, whatever the case", () => {
    expect(
      [file("clip.mp4"), file("clip.MOV"), file("clip.webm")].map(
        isSupportedSourceFile
      )
    ).toEqual([true, true, true])
  })

  it("refuses a video container it cannot store", () => {
    expect(isSupportedSourceFile(file("clip.mkv"))).toBe(false)
  })
})

describe("a video document", () => {
  it("is any video MIME, and nothing else", () => {
    expect(isVideoDocument({ mime_type: "video/mp4" })).toBe(true)
    expect(isVideoDocument({ mime_type: "video/quicktime" })).toBe(true)
    expect(isVideoDocument({ mime_type: "audio/mpeg" })).toBe(false)
    expect(isVideoDocument({ mime_type: null })).toBe(false)
  })
})
