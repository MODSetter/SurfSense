# ADR 0096: A shared artifact's link is public in Docker, exactly, and desktop sharing stays on this computer

- **Status:** Accepted
- **Date:** 2026-12-07
- **Amends:** [ADR 0074](0074-docker-sign-in-is-a-surfsense-page-that-caddy-enforces.md), whose sign-in gate covers every `/api/` route but `/api/health`

## Context

A shared artifact opens at `/notebook/<token>`, with its JSON at `/public/notebooks/<token>` and its files under `/public/notebooks/<token>/files/<role>` ([Studio](../architecture/studio.md#public-links)). The token is 256 random bits and is the only key: the desktop API has no accounts, so the viewer never signs in.

In the Docker image everything under `/api/` needs the instance's password ([ADR 0074](0074-docker-sign-in-is-a-surfsense-page-that-caddy-enforces.md), [Docker access](../architecture/docker-access.md)). Caddy serves the app at `/` and proxies `/api/*` with the prefix stripped, so the same page is `/api/notebook/<token>` there. Without an exemption, a viewer without the password gets `401`, and a link shared with someone outside the instance is useless.

The desktop is different: its API has no authentication, listens on loopback only, and its port changes at each launch. A desktop link therefore opens on that computer alone, while SurfSense runs, and nothing in the app can make it reachable elsewhere.

## Decision

- **Exactly the three share routes are exempt from Docker's sign-in,** beside `/api/health`: `/api/notebook/<token>`, `/api/public/notebooks/<token>` and `/api/public/notebooks/<token>/files/(primary|preview)`. They are anchored patterns over the token's URL-safe alphabet, matched on the path as Caddy routes it (decoded, case-blind, slashes merged, dot segments resolved). Nothing beneath or beside them is open, and a resolved path outside them is private again.
- **The token remains the only key,** as on the desktop: no session, no password, revocable by its owner, and answering the same `404` for unknown, revoked, expired, stale and unready shares.
- **The page's file links are relative to the page,** so `/api/notebook/<token>` resolves them under `/api` and `/notebook/<token>` resolves them at the root.
- **The desktop's link is presented as what it is:** it opens only on that computer, and only while SurfSense runs. The interface does not advise hosting the desktop app on a public address, since its API has no authentication of its own.
- **A public read exposes only what the artifact shows:** a revised copy serves its external file, never the primary with the internal comments, and a picture carries no body, which is its prompt or the user's edit instruction.

## Consequences

- Anyone with a Docker instance's share link reads that one artifact without the password; the instance's every other route still needs it. The exemption is narrow enough that a typo or an extra path segment falls back to sign-in.
- `access.test.ts` holds the patterns against encoded, doubled-slash and dot-segment forms, and the image test opens the three routes through Caddy with no session.
- Desktop sharing stays local by construction; this decision does not add a hosted relay or an upload.
- [Docker access](../architecture/docker-access.md) records the exemption, and [Studio](../architecture/studio.md#public-links) the rest.
