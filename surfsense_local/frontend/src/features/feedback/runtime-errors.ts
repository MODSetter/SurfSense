/**
 * The few session-log lines that say why a local runtime stopped, for the
 * report's link. Report issue copies the whole log, but most reports arrive
 * with it never pasted, so these are often the only lines that reach the issue.
 *
 * Only the runtimes' own errors and the supervisor's notes: the API's and the
 * workers' lines can name a person's documents, and those stay in the log the
 * person chooses to paste.
 */

// Sidecars whose output names models and their settings, never a person's documents.
const RUNTIMES = new Set([
  "llamacpp",
  "sdcpp",
  "audiocpp",
  "audiocpp-transcription",
])

// The newest few: a link has room for little more.
const MAX_LINES = 6
const MAX_LINE_LENGTH = 300

// `HH:MM:SS [source] text`, as session-log.ts keeps each line.
const LINE = /^\d\d:\d\d:\d\d \[([^\]]+)\] (.*)$/

// supervisor.ts's own words for a sidecar that exited unasked or never started.
const SUPERVISOR_NOTE = /^(crashed \(code=|failed to start \()/

// ggml's logger opens a line with the time since start, then the level.
const GGML_TIME = /\d+\.\d+\.\d+\.\d+ /g

const RUNTIME_ERROR = [
  // Measured on llama-server b11050, the build 2.4.0 ships:
  // "0.00.185.639 E srv  llama_server: failed to initialize router models: …"
  /\d+\.\d+\.\d+\.\d+ E /,
  // stable-diffusion.cpp's logger.
  /^\[(ERROR|FATAL)\]/,
  // What a runtime prints before its logger starts, such as a refused argument.
  /^(error|fatal)\b/i,
]

function isError(source: string, text: string): boolean {
  if (SUPERVISOR_NOTE.test(text)) return true
  return (
    RUNTIMES.has(source) && RUNTIME_ERROR.some((pattern) => pattern.test(text))
  )
}

/** The newest distinct error lines, oldest first, each cut to what a link can carry. */
export function runtimeErrors(lines: readonly string[]): string[] {
  const picked: string[] = []
  const seen = new Set<string>()
  for (
    let index = lines.length - 1;
    index >= 0 && picked.length < MAX_LINES;
    index -= 1
  ) {
    const line = lines[index]
    const match = LINE.exec(line)
    if (!match || !isError(match[1], match[2])) continue
    // A runtime that fails the same way on every start says so once, at its newest.
    const key = `${match[1]} ${match[2].replace(GGML_TIME, "")}`
    if (seen.has(key)) continue
    seen.add(key)
    picked.push(cut(line))
  }
  return picked.reverse()
}

function cut(line: string): string {
  if (line.length <= MAX_LINE_LENGTH) return line
  let end = MAX_LINE_LENGTH - 1
  // Half an emoji would reach the link as U+FFFD.
  const last = line.charCodeAt(end - 1)
  if (last >= 0xd800 && last <= 0xdbff) end -= 1
  return `${line.slice(0, end)}…`
}
