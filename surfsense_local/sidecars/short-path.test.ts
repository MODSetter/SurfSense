import assert from "node:assert/strict"
import { mkdirSync, mkdtempSync, realpathSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"
import test from "node:test"

import { isWindows } from "./platform.ts"
import { shortNameOf } from "./short-name-fixture.ts"
import { asciiSpelling } from "./short-path.ts"

const ASCII = /^[\x20-\x7e]*$/

test("keeps a plain ASCII path as it is", () => {
  const path = join(tmpdir(), "plain folder", "models")
  assert.equal(asciiSpelling(path), path)
})

test("keeps every path as it is off Windows", { skip: isWindows }, () => {
  assert.equal(asciiSpelling("/home/josé/models"), "/home/josé/models")
})

test("spells a folder outside ASCII by its short name", { skip: !isWindows }, (t) => {
  // Characters cmd would parse, were the path part of its command line.
  const folder = join(
    mkdtempSync(join(tmpdir(), "short-")),
    "José 张伟 & 100% (x) ^!",
    "models"
  )
  mkdirSync(folder, { recursive: true })
  if (shortNameOf(folder) === null) {
    t.skip("this volume keeps no short names")
    return
  }

  const spelled = asciiSpelling(folder)

  assert.notEqual(spelled, folder)
  assert.match(spelled, ASCII)
  assert.equal(realpathSync.native(spelled), realpathSync.native(folder))
})

test("keeps a missing folder's long spelling", { skip: !isWindows }, () => {
  // cmd shortens only the part that exists, which names nothing.
  const folder = join(mkdtempSync(join(tmpdir(), "short-")), "José", "models")
  assert.equal(asciiSpelling(folder), folder)
})
