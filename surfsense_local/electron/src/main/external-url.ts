// The only links the app hands to the OS browser: the SurfSense site, the
// project's own GitHub repository, its Discord invite, an OpenRouter model's
// page, where OpenRouter names a speech model's voices, and OpenAI's sign-in
// page for a ChatGPT subscription, Claude Code's install guide for a Claude
// plan, Gradium Studio, where a Gradium connection's voice IDs and key are, and a plugin provider's sign-in page that returns to SurfSense. Anything else is dropped so a crafted link in content
// cannot open arbitrary pages.
const SITE_HOSTS = new Set(["surfsense.com", "www.surfsense.com"])
const REPO_PATH = "/MODSetter/SurfSense"
const DISCORD_INVITE = "/ejRNvftDp9"
// `/<author>/<model>`'s shape. A few site pages share it, which only ever
// opens OpenRouter's own site; no other host or deeper path gets through.
const OPENROUTER_MODEL = /^\/[\w.-]+\/[\w.:-]+$/
const OPENAI_AUTHORIZE = "/api/accounts/authorize"
// A Claude plan runs the user's own Claude Code, which SurfSense never installs.
const CLAUDE_CODE_SETUP = "https://code.claude.com/docs/en/setup"
const GRADIUM_STUDIO = "https://studio.gradium.ai/"

// Only a sign-in that returns its code to the API's own loopback listener;
// one naming any other redirect would hand the code to someone else.
function isLoopbackSignIn(parsed: URL): boolean {
  if (parsed.hostname !== "auth.openai.com") return false
  if (parsed.pathname !== OPENAI_AUTHORIZE) return false
  let redirect: URL
  try {
    redirect = new URL(parsed.searchParams.get("redirect_uri") ?? "")
  } catch {
    return false
  }
  return (
    redirect.protocol === "http:" &&
    redirect.hostname === "127.0.0.1" &&
    redirect.pathname === "/callback"
  )
}

// A plugin's provider can be any host, so its page is recognised by what it
// asks: an authorization code, with PKCE, sent back to the plugin host's
// callback page or the API's loopback one, with the state SurfSense shapes.
const PLUGIN_CALLBACKS = /^(https:\/\/plugins\.surfsense\.com\/oauth\/callback|http:\/\/127\.0\.0\.1:\d{4,5}\/plugins\/oauth\/callback)$/
const PLUGIN_STATE = /^\d{4,5}\.[A-Za-z0-9_-]{16,256}$/

function isPluginSignIn(parsed: URL): boolean {
  const query = parsed.searchParams
  return (
    query.get("response_type") === "code" &&
    query.get("code_challenge_method") === "S256" &&
    Boolean(query.get("code_challenge")) &&
    PLUGIN_STATE.test(query.get("state") ?? "") &&
    PLUGIN_CALLBACKS.test(query.get("redirect_uri") ?? "")
  )
}

export function allowedExternalUrl(url: string): string | null {
  let parsed: URL
  try {
    parsed = new URL(url)
  } catch {
    return null
  }
  if (parsed.protocol !== "https:") return null
  if (SITE_HOSTS.has(parsed.hostname)) return parsed.href
  if (
    parsed.hostname === "github.com" &&
    (parsed.pathname === REPO_PATH ||
      parsed.pathname.startsWith(`${REPO_PATH}/`))
  ) {
    return parsed.href
  }
  if (parsed.hostname === "discord.gg" && parsed.pathname === DISCORD_INVITE) {
    return parsed.href
  }
  if (
    parsed.hostname === "openrouter.ai" &&
    OPENROUTER_MODEL.test(parsed.pathname) &&
    !parsed.search &&
    !parsed.hash
  ) {
    return parsed.href
  }
  if (parsed.href === CLAUDE_CODE_SETUP) return parsed.href
  if (parsed.href === GRADIUM_STUDIO) return parsed.href
  if (isLoopbackSignIn(parsed)) return parsed.href
  if (isPluginSignIn(parsed)) return parsed.href
  return null
}

/**
 * A link from content (a chat reply, a Studio document, a tool's result) that the
 * user confirmed in the app's link popup, which showed its host first. Any https
 * page; never another scheme, or an address carrying a user name or password.
 */
export function confirmedExternalUrl(url: string): string | null {
  let parsed: URL
  try {
    parsed = new URL(url)
  } catch {
    return null
  }
  if (parsed.protocol !== "https:" || parsed.username || parsed.password) {
    return null
  }
  return parsed.href
}
