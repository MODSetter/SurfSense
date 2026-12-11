/**
 * Windows' own answer to whether a folder has an ASCII short name, asked through
 * PowerShell's FileSystemObject rather than the cmd lookup under test, so a
 * broken lookup fails its tests instead of skipping them. Tests only.
 */
import { spawnSync } from "node:child_process"

const ASCII = /^[\x20-\x7e]+$/

/** The folder's short spelling, or null when this volume keeps none. */
export function shortNameOf(folder: string): string | null {
  const answer = spawnSync(
    "powershell.exe",
    [
      "-NoProfile",
      "-NonInteractive",
      "-Command",
      "(New-Object -ComObject Scripting.FileSystemObject).GetFolder($env:SURFSENSE_TEST_FOLDER).ShortPath",
    ],
    {
      env: { ...process.env, SURFSENSE_TEST_FOLDER: folder },
      encoding: "utf8",
      timeout: 30_000,
      windowsHide: true,
    }
  )
  const short = answer.status === 0 ? answer.stdout.trim() : ""
  return short !== "" && short !== folder && ASCII.test(short) ? short : null
}
