# Notes for Claude

This repository holds the Dixie Detail business system. Read this file first, then `docs/README.md`.

## Ground rules

- PostgreSQL is the single source of truth. The website, the calendars and outside services are mirrors or consumers, never sources.
- The business rules in `docs/reference/pricing.md` and `docs/reference/scheduling-and-calendars.md` are settled. Do not change a rule without the owner's say-so, and record any change in `docs/decisions/` in the same pull request.
- Prices come only from `data/price-matrix.csv` and the rules in `docs/reference/pricing.md`. Never hard-code a price.
- The final price is always calculated on the server. The website only displays it.
- The control app is reachable only over Tailscale. Never expose it publicly. The public API does three things: list services and prices, show open slots, take a booking.
- Secrets live only in Bitwarden Secrets Manager (project "Dixie Detail"). Never commit a secret or write one to disk in plaintext: not in `.env`, not in compose files, not in Docker environment variables (Docker saves those in its config on disk), not in logs, not in backups.
- The production host's only stored secret from Bitwarden is the machine-account token, encrypted with `systemd-creds` at `/etc/credstore.encrypted/dixie-bws-token.cred` (plus the health check's ping URL, decision 0125). Encrypt every stored credential with `systemd-creds encrypt --with-key=auto`, which never fails for lack of a TPM (decision 0130). Services load it with `LoadCredentialEncrypted=bws-token:/etc/credstore.encrypted/dixie-bws-token.cred`, fetch their secrets with `bws`, and hand them to containers as files on in-memory mounts, or keep them in process memory.
- The backup host has no Bitwarden access. It keeps only `RESTIC_PASSWORD` and `HEALTHCHECKS_BACKUP_HOST_URL`, each encrypted with `systemd-creds` (decision 0126). Never give it the token or another secret.
- `.env` holds non-secret settings only. `.env.example` lists those settings and the names of the Bitwarden secrets.
- Development and tests use made-up throwaway values in `app/dixie/settings_dev.py`, never Bitwarden and never a real secret (decision 0045). The production image leaves that file out, and `tools/run-tests.sh` fails if it ever gets in. Production settings never import it.
- Card details never touch the server.
- Texts go only to customers with recorded consent of the right kind (appointment or follow-up). See `docs/reference/text-messages.md`.

## Owner's environment

- Two hosts, named by role in prose (decision 0128): the production host, a dedicated mini PC that runs only the stack, and the backup host, the former server (hostname `grassman-server`), which keeps the backups and runs unrelated software too. Both run Ubuntu Server 26.04 LTS with Docker. Their plain `timeout` is uutils', not GNU's (see `ops/lib/restic.sh`). Clients: Fedora Workstation and a Google Pixel 9a.
- On each host, the code lives at `/srv/dixie-detail`. The systemd units, ops scripts and docs assume that path. `ops/deploy.sh` installs `ops/*.service` and `ops/*.timer` on the production host only; the backup host's units are in `ops/backup-host/`.
- Linux-first. Anything the owner runs locally must work on Fedora.
- Eastern time for everything customer-facing.

## Conventions

- One issue per task, one short branch per issue, merged by pull request.
- Plain, specific wording in customer-facing text. Every text message starts with "Dixie Detail:".
- Write in US English (color, behavior, canceled, catalog) in docs, data files, code comments, user-facing text and test names. Third-party names, commands and library identifiers keep their own spelling.

## Documentation

- `docs/` and `data/` are the knowledge base for the owner, future staff and the business's AI assistants. Follow `docs/CONVENTIONS.md` for every change.
- Docs are part of done. A pull request that changes behavior, a setting, a secret name, a server path or a business rule updates the matching docs and data files in the same pull request. A changed rule or design choice also gets a new record in `docs/decisions/`.
- Every docs file has a header block. Use `status: planned` and the future tense for anything not built yet; when you build it, change the status to `current` and the text to the present tense.
- Code is the authority on what exists. If the docs and the code disagree, fix whichever is wrong and say so in the pull request.
- When you solve a problem on the server, add it to `docs/operations/troubleshooting.md`.
- Never put secret values or real customer data in docs, data files, issues or pull requests. Use invented examples.
- This repository is published as a public portfolio copy by `tools/publish-portfolio.sh` (decisions 0063 and 0111). It publishes only the paths in `data/portfolio-include.txt`, never anything under `docs/operations/` or marked `visibility: restricted`, and replaces server addresses and a few private details in every commit. A new top-level folder or docs folder is left out of the portfolio until it is added to that list. Write everything as if it were public after those replacements: no secrets, no customer data, no personal details about the owner's family. Refer to server-specific values by their setting name (for example "the tailnet name in `DJANGO_ALLOWED_HOSTS`") instead of writing the value.
- Run `python3 tools/check_docs.py` before opening a pull request; it must pass.

## Tests

- GitHub tests only two things by itself: Dependabot's pull requests, and the server scripts on Ubuntu 26.04 (decision 0194). A skipped Tests or Site check is not a pass. For everything else (decision 0193), run the tests on the workstation before opening a pull request, and say in it what ran and how it ended.
- Run `tools/run-tests.sh` before opening a pull request that touches `app/`, `ops/`, `tools/` or `data/`; it must pass. It runs pytest in a container against a throwaway PostgreSQL 18 database, with Podman on the workstation.
- Run the website's checks (`docs/guides/previewing-and-deploying-the-website.md`, "Run the checks") before opening a pull request that touches `site/` or `data/`; they must pass.
- The Server scripts check (`.github/workflows/ops.yml`) starts by itself on a pull request that changes `ops/`, `tools/`, `compose.yaml`, `site/workers/` or `docs/operations/`. It must pass before the merge.
- Phase 1 conventions are in decisions 0045 to 0052: htmx pages, exact decimals for money, UTC storage with Eastern display, 10-digit phone numbers, change history, Baserow ids on imported records, and Django sign-in over Tailscale.
