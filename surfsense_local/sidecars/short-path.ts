/**
 * The ASCII spelling Windows keeps for a folder, for a binary that cannot take
 * any other.
 *
 * llama-server b11050 on Windows mishandles every path character outside
 * ASCII, whatever the code page: a `--models-dir` or `--models-preset` under
 * `C:\Users\José` or `C:\Users\张伟` reads as missing and the router exits 1,
 * and a router whose own executable sits under such a folder starts but cannot
 * start a model ("failed to spawn server instance"). Measured on both names, on
 * a Western (cp1252) install. The paths it reads from the preset file are not
 * affected: those load as UTF-8.
 *
 * A one-click install puts the binary under the profile folder, and the models
 * live there too, so every Windows user whose account name is not plain ASCII
 * had no local runtime at all. Windows answers to each folder's 8.3 short name,
 * which is ASCII, so the binary is started by that spelling instead.
 *
 * sd-server reads its model flags the same way, "not found" for both names, and
 * loads the same files by their short names. audio.cpp reads a long `--config`
 * under `张伟` as missing too, though not under `José`, whose é cp1252 has.
 * The models its config names are beyond this: it turns a short model path
 * back into the long one and opens that as UTF-8, so it fails at startup
 * ("failed to read GGUF metadata"), where the long path fails each request
 * ("model path does not exist"). The API writes them long.
 */
import { spawnSync } from "node:child_process"
import { existsSync, statSync } from "node:fs"

import { isWindows } from "./platform.ts"

const ASCII = /^[\x20-\x7e]*$/

// cmd's `%~s` is the only short-name lookup without a native module. The path
// arrives as a variable, so nothing in it is parsed as a command.
const SHORT_NAME = '/d /q /s /c "for %I in ("%SURFSENSE_LONG_PATH%") do @echo %~sI"'

/** One lookup per path while its short name still names it (see `sameFile`). */
const spelled = new Map<string, string>()

/**
 * Whether two spellings name one file or folder now. A short name freed by a
 * delete passes to the next file that needs one, so a model deleted and
 * installed again can find its remembered alias naming another model. A volume
 * that reports no file ids proves nothing, and is asked again.
 */
function sameFile(a: string, b: string): boolean {
  try {
    const one = statSync(a, { bigint: true })
    const two = statSync(b, { bigint: true })
    return one.ino !== 0n && one.dev === two.dev && one.ino === two.ino
  } catch {
    return false
  }
}

/**
 * The path as given, unless it is a Windows path with a character outside ASCII
 * and the volume keeps short names: then its short spelling, which names the
 * same folder. A volume with short names turned off keeps the long spelling,
 * which is no worse than before.
 */
export function asciiSpelling(path: string): string {
  if (!isWindows || ASCII.test(path)) return path
  const known = spelled.get(path)
  if (known !== undefined && sameFile(known, path)) return known

  const lookup = spawnSync(process.env.ComSpec ?? "cmd.exe", [SHORT_NAME], {
    env: { ...process.env, SURFSENSE_LONG_PATH: path },
    // ASCII either way; anything else fails the test below.
    encoding: "latin1",
    stdio: ["ignore", "pipe", "ignore"],
    timeout: 5000,
    windowsHide: true,
    windowsVerbatimArguments: true,
  })
  // No cmd, a timeout, or a missing folder, which comes back only partly
  // shortened: the long spelling, as before.
  const short = lookup.status === 0 ? lookup.stdout.trim() : ""
  if (short === "" || !ASCII.test(short) || !existsSync(short)) return path
  spelled.set(path, short)
  return short
}
