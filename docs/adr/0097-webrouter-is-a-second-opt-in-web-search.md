# ADR 0097: WebRouter is a second web search, off until the user turns it on, and a named SearXNG server wins

- **Status:** Accepted
- **Date:** 2026-12-05, revised 2026-12-07
- **Supersedes:** in part [ADR 0092](0092-surfsense-is-free-and-licensing-is-off.md): web search staying off until the user names a SearXNG server
- **Source:** the [WebRouter search proposal](https://github.com/MODSetter/SurfSense/pull/2487), merged 5 Dec 2026

## Context

Since 2.4.0 web search has no default server ([ADR 0092](0092-surfsense-is-free-and-licensing-is-off.md)). Until the user names a SearXNG server, Add from the web and the agent's `search_web` say search is off. Naming one means running SearXNG, or finding a public instance that serves `json`, which public instances usually do not, so for most people search stays off.

[WebRouter](https://github.com/Nimbleway/webrouter) is an Apache-2.0 Python library that puts one `search` call in front of many search APIs. With no key it uses the public keyless tiers several vendors offer, within each vendor's limits. It runs in the backend's process, with no server between the user and the vendors. The WebRouter open source project is developed by Nimbleway.com; Nimble is first in its keyless order.

## Decision

- **Opt-in, and SearXNG first.** A **Search through WebRouter** switch in Settings › Network, off on a new install and after an upgrade. A named server is always asked; WebRouter answers only when the switch is on and no server is named.
- **A second search, not a plugin.** Plugins are remote MCP servers and serve only Agentic chats; search also serves Add from the web. It sits beside SearXNG behind the same rows and the same two errors.
- **One question names six hosts, and each is checked as it is reached.** A search may reach any of the six, so the first search asks about all of them in one question ([ADR 0060](0060-one-consent-question-per-user-action.md)), worded as search services rather than a server. SurfSense walks the vendors itself, one at a time, checking each host right before it is sent the query, and stamps as called only the vendors it reached.
- **Only those six, at one version.** SurfSense names each vendor to WebRouter and pins WebRouter, and the two vendor SDKs whose clients it replaces, to exact versions, so a vendor a later release adds is never asked. A test fails when WebRouter's own keyless search order is not those six in that order, and another when a vendor's host moves.
- **No key is ever used, and nothing but the query is sent.** WebRouter is built with `use_environment=False`: a key the user set for another tool is never billed by a search they did not tie to it. Two vendor SDKs read more than keys from the environment, and add details of the machine: Tavily's sends `TAVILY_PROJECT` and `TAVILY_ORG_ID` as account ids and reads its own proxy variables, and Nimble's sends `CLIENT_SOURCE` and the OS, architecture and Python runtime. SurfSense gives both an HTTP client of its own that sends only the headers a keyless search needs, only to the vendor's host, and follows no redirect, as WebRouter's clients for the other four do not either.
- **A search follows the choice as it stands.** Each vendor's host is checked right before it is sent the query, and so is the choice itself: when the user turns search off, or names a server, while a search runs, no later vendor is sent anything, and the search answers as one started then would. Each vendor but the last gets at most half the time left, so one that hangs leaves the others time to answer.
- **One page.** WebRouter's search takes a count but no offset: up to ten results per search for this initial integration.
- **Only search.** Pages are still read on the user's own connection; WebRouter's extract is not used.

## Consequences

- Search works with no server and no key once the user turns it on and answers one question.
- Each vendor reached gets the query and the user's IP address, as a SearXNG server does. A search the agent writes can carry words from chats or files.
- No capacity is promised. When every vendor tried answers without searching (rate-limited, say), the search fails as a server that answered without searching does (`search_failed`); when none could be reached, as an unreachable server does (`search_unreachable`).
- A WebRouter upgrade is a change here: the pins, the six vendors and their hosts, and the question move together.
- WebRouter is imported only when a search uses it, so an install that never turns it on never loads it or reads its data files.
- Letting a user paste a key for a vendor, or turning WebRouter on by default, are separate decisions.
