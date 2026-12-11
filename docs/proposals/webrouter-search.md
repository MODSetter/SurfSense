---
status: proposed
code:
  - surfsense_local/backend/modules/documents/web_sources/web_search/
  - surfsense_local/backend/modules/agent/tool_endpoint/search_web.py
  - surfsense_local/backend/alembic/versions/
  - surfsense_local/backend/bundling/
  - surfsense_local/frontend/src/features/sources/web/
---

# Web search with no server, through WebRouter

> Settings › Network gains a second way to search: **Search through WebRouter**, off until the user turns it on. It needs no server and no key. A SearXNG server the user names still wins, so nothing changes for anyone who hosts one.

Since 2.4.0 web search has no default server ([ADR 0092](../adr/0092-surfsense-is-free-and-licensing-is-off.md)). Until the user names a SearXNG server, Add from the web answers `409 search_server_none` and the agent's `search_web` says search is off ([sources from the web](../architecture/web-sources.md)). Naming one means running SearXNG, or finding a public instance with `json` in its `search.formats`, which public instances usually leave out. For most people search stays off.

[WebRouter](https://github.com/Nimbleway/webrouter) is an Apache-2.0 Python library that puts one `search` call in front of many web search APIs. With no key it uses the public keyless tiers several vendors offer, subject to each vendor's limits, and falls back to the next when one is rate-limited or down. No capacity is promised: a search that every tier refuses fails as an unreachable server does today. It runs in the backend's own process; there is no WebRouter server between the user and the vendors.

Disclosure: The WebRouter open source project is developed by Nimbleway.com. Nimble is first in its current keyless search order.

## What changes

| | Today | With this |
|---|---|---|
| Settings › Network, search | a SearXNG address field | the same field, and a **Search through WebRouter** switch, off |
| A search, no server named, switch off | `409 search_server_none` | the same |
| A search, no server named, switch on | `409 search_server_none` | one page of up to 10 results from WebRouter |
| A search, server named | the server's results | the server's results, whatever the switch says |
| First search through WebRouter | | one question naming its six hosts (below) |
| Show more | up to five pages | the same for SearXNG; none for WebRouter |
| The agent's `search_web` | the server's results, or "search is off" | the chosen search's results; page 2 on WebRouter answers that there are no more |
| `GET /web-search/server` | `{url}` | `{url, webrouter}` |
| New route | | `PUT /web-search/webrouter` `{on}` |

## Decisions

- **Opt-in, and SearXNG first.** The switch is off on a new install and after an upgrade. A named server is always asked; WebRouter answers only when the switch is on and no server is named. Someone who hosts SearXNG never sends a query anywhere new.
- **A second choice, not a plugin.** Plugins are remote MCP servers ([adding a plugin](../../backend/plugins/registry/README.md)) and serve only Agentic chats. Search also serves Add from the web, and WebRouter has no server to list. It sits next to `searxng.py`, behind the same `Found` rows and the same two errors, so the dialog, its rows and the YouTube filter are unchanged.
- **One question, every host.** The keyless order is `sdk.nimbleway.com`, `api.tavily.com`, `api.you.com`, `mcp.exa.ai`, `search.parallel.ai` and `api.keenable.ai`. A host is asked only when those before it fail, so a search may reach any of them, and the first search asks about all six in one question, as [ADR 0060](../adr/0060-one-consent-question-per-user-action.md) asks of one action. Each receives what a SearXNG server receives: the query and the user's IP address. Asking about the first alone and failing over silently was ruled out: it would send queries to hosts the user never saw named.
- **Each host checked as it is reached.** The question is asked once, but SurfSense walks the six itself, one at a time, rather than through WebRouter's own fallback. Right before a vendor is sent the query, its host is checked again in Settings › Network: one the user turned off since, even while an earlier vendor was still answering, is skipped and receives nothing. Only a vendor actually sent the query is stamped with a last call, so when the first answers, the other five show none. If every host was turned off, the question comes back. Add from the web and the agent's tool do the same.
- **Only those six.** SurfSense names each of the six vendors to WebRouter in turn, so one that a later WebRouter adds is never asked, and pins WebRouter to one exact version. A test fails when that version names a vendor or calls a host other than these, so an upgrade that moves one changes the list, and the question with it, in the same change. ADR 0060 refuses a host the user was not asked about; this keeps WebRouter from reaching one.
- **No key is ever used.** WebRouter is built with `use_environment=False`. A key the user set in their shell for another tool, such as `TAVILY_API_KEY`, would otherwise be billed by a search they never tied to it. No call is billed to the user.
- **One page.** For this initial integration, a search through WebRouter returns up to ten results. WebRouter's `search` takes a result count but no page offset, so a search has one page, `more` is false, and Show more does not show. Fetching more by repeating the query with a bigger count would re-send it and is left for later.
- **Failures keep their two codes.** No vendor reached, a proxy refusing them all, or the call outlasting 30 seconds is `search_unreachable`; vendors that answered without results, such as all rate-limited, is `search_failed`. Each names `WebRouter` where it names a server's host today.
- **The setting is one column.** `web_search_settings.webrouter`, a boolean, `false` by default, added by a migration. `searxng_url` keeps its meaning.
- **Only search.** Reading a page stays on curl_cffi and trafilatura, on the user's own connection. WebRouter's extract would send the page's address to a vendor, which the user did not ask for.

## Size

`webrouter` 0.17 adds `webrouter`, `nimble-python`, `tavily-python`, `tiktoken` and `distro`: about 17 MB installed, of which `web_router` is 12 MB. 6.5 MB of that is its catalog of vendor data APIs (`web_router/data/vendors/`), which a search with `data_apis=False` does not need. The spec in [`bundling/`](../../surfsense_local/backend/bundling/backend.spec) leaves it out if a frozen build shows search never opens it, as [`unused_payload.py`](../../surfsense_local/backend/bundling/unused_payload.py) leaves out other unread files ([packaging](../architecture/packaging.md)). The files WebRouter does read by path, such as `web_router/data/chains.json`, are named in the spec's inputs.

## Work

1. **Backend.** `webrouter_search.py` beside `searxng.py`; `chosen_search.py`, which both the dialog's route and the agent's tool call; the column, its migration and the route. A prototype of this step is built and tested (below), on [a branch of a fork](https://github.com/davitk-dotcom/SurfSense/tree/feat/webrouter-search).
2. **Frontend.** The switch in [`search-server-setting.tsx`](../../surfsense_local/frontend/src/features/sources/web/search-server-setting.tsx); the dialog's "search is off" text naming both ways; the consent prompt's `web_search` wording for several hosts.
3. **Docs and packaging.** [Sources from the web](../architecture/web-sources.md), [egress](../architecture/egress.md) and [agent](../architecture/agent.md); the user docs' [sources](../../www/content/docs/v2/sources.mdx), [agent](../../www/content/docs/v2/agent.mdx), [privacy](../../www/content/docs/v2/privacy.mdx) and [web research guide](../../www/content/docs/v2/guides/web-research.mdx) pages; the spec's inputs and payload filter.

## Not decided here

- **Keys.** Letting a user paste a key for one vendor, which would take it ahead of the free tiers, needs a place to keep it and a billing note. Not in this proposal.
- **A default.** WebRouter stays off. Turning it on for new installs would be a change to ADR 0092 and its own decision.

## Checks

- **Tests,** on the prototype: `test_webrouter_search.py` (results become rows, keys are not used, only the six vendors are tried, in order, and their hosts are the ones WebRouter calls, a host turned off mid-search is sent nothing, page 2 sends nothing, failures map to the two codes), `test_search_webrouter.py` (off by default, one question names all six hosts, one page of rows, a named server wins, a failure names WebRouter, a vendor turned off while Nimble answers receives no query, and only the vendor that answered gets a last call), three more in `test_web_tools.py` (the agent gets one page, and the same two checks for its search) and `test_migration_0037.py` (an upgrade keeps the server and leaves the switch off). The backend’s full suite passes with them: 8,074 passed.
- **Live,** through the app's own route with real vendors and no key: "rust async runtimes", 10 rows in 3.7 s; "who won the 2026 champions league final", 10 rows in 2.9 s; YouTube "langgraph tutorial", 10 video rows in 13.6 s. Adding a row then asks about that page's host, as it does after a SearXNG search.
- **Frozen build,** on the implementation PR: a search through WebRouter from the packaged app on each platform, and the installer's size before and after.
- **Manual:** the switch on and off, with and without a named server, the six-host question, allowing it, a search, and the agent searching in an Agentic chat.
