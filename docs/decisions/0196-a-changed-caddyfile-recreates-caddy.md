---
id: 196
title: "A deploy checks the Caddyfile, recreates Caddy when it changed, and asks the public door"
summary: "deploy.sh validates caddy/Caddyfile first, a label with its hash makes docker compose up recreate caddy only when it changed, and the deploy fails unless /pay/ and /receipt/ reach the app."
date: 2026-12-30
area: infrastructure
status: accepted
audience: [owner, developer]
visibility: internal
updated: 2026-12-30
supersedes: []
superseded_by: []
tags: [deploy, caddy, docker, receipts]
related: [ops/lib/deploy.sh, ops/lib/stack.sh, compose.yaml, caddy/Caddyfile, tools/test-deploy.sh, docs/decisions/0125-the-stack-restarts-itself-deploys-in-place-and-the-tunnel-reaches-only-caddy.md, docs/decisions/0190-receipts-sent-by-hand-from-one-page.md, docs/operations/deploying-changes.md, docs/operations/troubleshooting.md]
---

# 0196: A deploy checks the Caddyfile, recreates Caddy when it changed, and asks the public door

**Status:** accepted · **Date:** 2026-12-30 · **Area:** infrastructure

## Context

Receipt links (decision 0190) got an empty 404 after their deploy, while pay links worked. The new Caddyfile let them through, but the running Caddy still had the old rules: `docker compose up` doesn't notice a changed file behind a bind mount, and Caddy's admin API is off, so it reads the file only when it starts. Restarting Caddy by hand fixed it on 2026-12-30. Nothing in the deploy had said that a customer's link was broken.

## Decision

- **The caddy service has a label with the Caddyfile's SHA-256,** which `ops/lib/stack.sh` works out for every script that runs `docker compose up`. A changed file changes the label, and `up` recreates the container; an unchanged one leaves it running.
- **The deploy runs `caddy validate` on the new file before anything else changes,** in a throwaway container of the same image with no network. A broken file stops the deploy, and the running stack is left as it was.
- **The deploy ends by asking the public door** (172.31.250.20:8080, from the host) for `/pay/` and `/receipt/` with a made-up code. Each must answer with the app's own not-found page. Otherwise the deploy fails and names the path. The containers it changed keep running.
- **The public door's catch-all says "Not found"** instead of sending an empty page.

**What it amends:**

| Decision | What changes | What stands |
| --- | --- | --- |
| [0125](0125-the-stack-restarts-itself-deploys-in-place-and-the-tunnel-reaches-only-caddy.md) | A deploy also validates the Caddyfile before it changes anything, recreates Caddy when that file changed, and checks the public door last | The order of a deploy, never `down` and never `--force-recreate` |

## Alternatives considered

- **Restart Caddy on every deploy.** Simple, but it drops requests for a few seconds each time, for a file that rarely changes.
- **Turn on Caddy's admin API and reload.** One more way in, on the container that faces the tunnel.
- **Ask `https://api.dixiedetail.com` instead of Caddy itself.** While the tunnel is held, that is another host or none, and the public health check already covers the way through Cloudflare.

## Consequences

- The first deploy with this recreates Caddy once, because the running container has no label.
- `docker compose up` typed by hand leaves the hash out, so it recreates Caddy, and so does the next deploy. Both are harmless.
- The words "one of ours" on the two not-found pages are what the deploy looks for; `tools/test-deploy.sh` checks they are still there.
