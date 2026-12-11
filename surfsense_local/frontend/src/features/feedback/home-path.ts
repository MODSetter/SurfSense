// A home folder in a reason the API wrote, as written, with forward slashes,
// or escaped in a Python repr. The page does not know the home, so the user
// name is read from what follows the users folder.
//
// One word of a name has no separator, quote, colon or space in it. An
// apostrophe followed by more of the word (O'Brien) is part of it; one followed
// by a space, punctuation or the end closes a quoted path.
const WORD = String.raw`[^\\/'"\s:]+(?:'[^\\/'"\s:,;)\]][^\\/'"\s:]*)*`
// Words with spaces between them (Ana María) only where a separator follows,
// as it does inside a longer path. A home folder that ends the path is taken as
// one word, so the sentence after it ("/home/ana is not accessible") stays.
const NAME = String.raw`(?:${WORD}(?: +${WORD})*(?=[\\/])|${WORD})`
const WINDOWS_HOME = new RegExp(
  String.raw`[A-Za-z]:(?:\\+|/)(?:Users|Documents and Settings)(?:\\+|/)${NAME}`,
  "gi"
)
// Not after a host name or a path segment, so a URL's /users/1 stays.
const POSIX_HOME = new RegExp(
  String.raw`(^|[^\w.~-])(?:/var)?/(?:Users|home)/${NAME}`,
  "g"
)

/**
 * The text with each home folder replaced by `~`, as the session log does, for
 * a line that goes into a public issue. Anything else in it stays.
 */
export function withHomeAsTilde(text: string): string {
  return text.replace(WINDOWS_HOME, "~").replace(POSIX_HOME, "$1~")
}
