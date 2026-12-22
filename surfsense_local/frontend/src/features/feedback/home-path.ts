// A home folder in a reason the API wrote, as written, with forward slashes,
// or escaped in a Python repr. The page does not know the home, so the user
// name is read from what follows the users folder.
//
// One word of a name has no separator, quote, colon or space in it. An
// apostrophe followed by more of the word (O'Brien) is part of it; one followed
// by a space, punctuation or the end closes a quoted path.
const WORD = String.raw`[^\\/'"\s:]+(?:'[^\\/'"\s:,;)\]][^\\/'"\s:]*)*`
// Unquoted, words with spaces between them (Ana María) count only where a
// separator follows, as inside a longer path. A home folder that ends the path
// is one word, so the sentence after it ("/home/ana is not accessible") stays.
const NAME = String.raw`(?:${WORD}(?: +${WORD})*(?=[\\/])|${WORD})`
// Right after a quote, the name runs to the closing quote or the next
// separator, spaces and all: '/Users/Ana María' is all home folder.
const QUOTED_NAME = String.raw`[^\\/'"\r\n]+(?:'[^\\/'"\s,;:)\]][^\\/'"\r\n]*)*`
const WINDOWS = String.raw`[A-Za-z]:(?:\\+|/)(?:Users|Documents and Settings)(?:\\+|/)`
const POSIX = String.raw`(?:/var)?/(?:Users|home)/`
const QUOTED_WINDOWS_HOME = new RegExp(
  String.raw`(['"])${WINDOWS}${QUOTED_NAME}`,
  "gi"
)
const QUOTED_POSIX_HOME = new RegExp(
  String.raw`(['"])${POSIX}${QUOTED_NAME}`,
  "g"
)
const WINDOWS_HOME = new RegExp(`${WINDOWS}${NAME}`, "gi")
// Not after a host name or a path segment, so a URL's /users/1 stays.
const POSIX_HOME = new RegExp(String.raw`(^|[^\w.~-])${POSIX}${NAME}`, "g")

/**
 * The text with each home folder replaced by `~`, as the session log does, for
 * a line that goes into a public issue. Anything else in it stays.
 */
export function withHomeAsTilde(text: string): string {
  return text
    .replace(QUOTED_WINDOWS_HOME, "$1~")
    .replace(QUOTED_POSIX_HOME, "$1~")
    .replace(WINDOWS_HOME, "~")
    .replace(POSIX_HOME, "$1~")
}
