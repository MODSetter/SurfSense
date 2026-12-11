import { describe, expect, it } from "vitest"

import { withHomeAsTilde } from "./home-path"

describe("withHomeAsTilde", () => {
  it("replaces a Windows home as written, with forward slashes and escaped", () => {
    expect(withHomeAsTilde("C:\\Users\\Ana María\\Plan.docx is open")).toBe(
      "~\\Plan.docx is open"
    )
    expect(withHomeAsTilde("open 'c:/users/ana/Plan.docx'")).toBe(
      "open '~/Plan.docx'"
    )
    expect(withHomeAsTilde("'C:\\\\Users\\\\ana\\\\Plan.docx'")).toBe(
      "'~\\\\Plan.docx'"
    )
  })

  it("replaces a macOS or Linux home", () => {
    expect(withHomeAsTilde("No such file: '/Users/ana/Plan.pdf'")).toBe(
      "No such file: '~/Plan.pdf'"
    )
    expect(withHomeAsTilde("/home/ana/snap/x and /var/home/bo/y")).toBe(
      "~/snap/x and ~/y"
    )
  })

  it("takes an apostrophe in a user name but stops at a closing quote", () => {
    expect(withHomeAsTilde('"C:\\\\Users\\\\O\'Brien\\\\Plan.docx"')).toBe(
      '"~\\\\Plan.docx"'
    )
    expect(withHomeAsTilde("C:\\Users\\O'Brien Smith\\Plan.docx")).toBe(
      "~\\Plan.docx"
    )
    expect(withHomeAsTilde("/Users/o'brien/Plan.pdf")).toBe("~/Plan.pdf")
    expect(
      withHomeAsTilde("Permission denied: 'C:\\\\Users\\\\ana', try again")
    ).toBe("Permission denied: '~', try again")
    expect(withHomeAsTilde("open '/home/ana' now")).toBe("open '~' now")
  })

  it("keeps the sentence after a home folder that ends the path", () => {
    expect(
      withHomeAsTilde("Permission denied: /home/ana is not accessible")
    ).toBe("Permission denied: ~ is not accessible")
    expect(withHomeAsTilde("C:\\Users\\ana could not be read")).toBe(
      "~ could not be read"
    )
    expect(withHomeAsTilde("C:\\Users\\ana could not read C:\\data")).toBe(
      "~ could not read C:\\data"
    )
  })

  it("takes a whole quoted home folder, spaces and apostrophes included", () => {
    expect(withHomeAsTilde("open '/Users/Ana María' failed")).toBe(
      "open '~' failed"
    )
    expect(withHomeAsTilde("open '/Users/Ana María/notes.md' failed")).toBe(
      "open '~/notes.md' failed"
    )
    expect(withHomeAsTilde(`open "C:\\Users\\O'Brien Smith" failed`)).toBe(
      `open "~" failed`
    )
    expect(
      withHomeAsTilde(`open "C:\\Users\\O'Brien Smith\\notes.md" failed`)
    ).toBe(`open "~\\notes.md" failed`)
  })

  it("keeps a URL's path and text with no home in it", () => {
    const text =
      "Client error '404 Not Found' for url 'http://127.0.0.1:8000/users/1/home/2'"
    expect(withHomeAsTilde(text)).toBe(text)
  })
})
