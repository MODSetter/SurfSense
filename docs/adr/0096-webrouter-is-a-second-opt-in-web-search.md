# ADR 0096: WebRouter is a second web search, off until the user turns it on, and a named SearXNG server wins

- **Status:** Accepted
- **Date:** 2026-12-05
- **Source:** the [WebRouter search proposal](https://github.com/MODSetter/SurfSense/pull/2487), merged 5 Dec 2026

## Context

Since 2.4.0 web search has no default server ([ADR 0092](0092-surfsense-is-free-and-licensing-is-off.md)). Until the user names a SearXNG server, Add from the web and the agent's `search_web` say search is off. Naming one means running SearXNG, or finding a public instance that serves `json`, which public instances usually do not, so for most people search stays off.

[WebRouter](https://github.com/Nimbleway/webrouter) is an Apache-2.0 Python library that puts one `search` call in front of many search APIs. With no key it uses the public keyless tiers several vendors offer, within each vendor's limits. It runs in the backend's process, with no server between the user and the vendors. The WebRouter open source project is developed by Nimbleway.com; Nimble is first in its keyless order.

## Decision

- **Opt-in, and SearXNG first.** A **Search through WebRouter** switch in Settings › Network, off on a new install and after an upgrade. A named server is always asked; WebRouter answers only when the switch is on and no server is named.
- **A second search, not a plugin.** Plugins are remote MCP servers and serve only Agentic chats; search also serves Add from the web. It sits beside SearXNG behind the same rows and the same two errors.
- **One question names six hosts, and each is checked as it is reached.** A search may reach any of the six, so the first search asks about all of them in one question ([ADR 0060](0060-one-consent-question-per-user-action.md)), worded as search services rather than a server. SurfSense walks the vendors itself, one at a time, checking each host right before it is sent the query, and stamps as called only the vendors it reached.
- **Only those six, at one version.** SurfSense names each vendor to WebRouter and pins WebRouter to an exact version, so a vendor a later release adds is never asked. A test fails when that version names a vendor or a host other than the six.
- **No key is ever used.** WebRouter is built with `use_environment=False`: a key the user set for another tool is never billed by a search they did not tie to it.
- **One page.** WebRouter's search takes a count but no offset: up to ten results per search for this initial integration.
- **Only search.** Pages are still read on the user's own connection; WebRouter's extract is not used.

## Consequences

- Search works with no server and no key once the user turns it on and answers one question.
- Each vendor reached gets the query and the user's IP address, as a SearXNG server does. A search the agent writes can carry words from chats or files.
- No capacity is promised. When every free tier refuses, the search fails as an unreachable server does.
- A WebRouter upgrade is a change here: the pin, the six vendors and their hosts, and the question move together.
- Letting a user paste a key for a vendor, or turning WebRouter on by default, are separate decisions.
