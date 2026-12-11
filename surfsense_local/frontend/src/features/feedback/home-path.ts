// A home folder in a reason the API wrote, as written, with forward slashes,
// or escaped in a Python repr. The page does not know the home, so the user
// name is whatever follows the users folder, up to the next separator or quote.
// An apostrophe followed by more of a name (O'Brien) is part of it; one
// followed by a space, punctuation or the end closes a quoted path.
const WINDOWS_HOME =
  /[A-Za-z]:(?:\\+|\/)(?:Users|Documents and Settings)(?:\\+|\/)[^\\/'"\r\n]+(?:'[^\\/'"\s,;:)\]][^\\/'"\r\n]*)*/gi
// Not after a host name or a path segment, so a URL's /users/1 stays.
const POSIX_HOME =
  /(^|[^\w.~-])(?:\/var)?\/(?:Users|home)\/[^/'"\r\n]+(?:'[^/'"\s,;:)\]][^/'"\r\n]*)*/g

/**
 * The text with each home folder replaced by `~`, as the session log does, for
 * a line that goes into a public issue. Anything else in it stays.
 */
export function withHomeAsTilde(text: string): string {
  return text.replace(WINDOWS_HOME, "~").replace(POSIX_HOME, "$1~")
}
