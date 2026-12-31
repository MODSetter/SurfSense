export type FrontMatterEntry = { key: string; value: string }

export type SplitMarkdown = {
  /** Top-level keys in file order; null when the file opens without a block. */
  frontMatter: FrontMatterEntry[] | null
  body: string
}

// Only a block on the very first line counts, as Pandoc, Quarto and Jekyll read it.
const BLOCK = /^---[ \t]*\r?\n([\s\S]*?)\r?\n(?:---|\.\.\.)[ \t]*(?:\r?\n|$)/
const TOP_LEVEL_KEY = /^([A-Za-z0-9_][\w.-]*)[ \t]*:(.*)$/

/** Splits leading YAML front matter from the body, so `title: x` then `---` is
 *  not read as a heading. Shown, never interpreted: no YAML parser, no types. */
export function splitFrontMatter(markdown: string): SplitMarkdown {
  const match = BLOCK.exec(markdown)
  if (!match) return { frontMatter: null, body: markdown }

  const entries: FrontMatterEntry[] = []
  for (const line of match[1].split(/\r?\n/)) {
    const key = TOP_LEVEL_KEY.exec(line)
    if (key) {
      entries.push({ key: key[1], value: key[2].trim() })
    } else if (entries.length > 0 && line.trim() !== "") {
      // A nested map or list stays with the key above it, as written.
      const last = entries[entries.length - 1]
      last.value = last.value ? `${last.value}\n${line}` : line
    }
  }
  return { frontMatter: entries, body: markdown.slice(match[0].length) }
}
