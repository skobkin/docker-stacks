## 2026-12-05 - Traefik/Anubis: update the live middleware file

### Affected stacks

- `traefik` (live `config/dynamic/anubis.yml`)
- `anubis`

### Explanation

Two changes in `traefik/config/dynamic/anubis.yml.dist`:

- The `anubis-static` router (`PathPrefix(\`/.within.website/\`)`) had `priority: 1`. Traefik ranks routers by rule length unless a priority is set, so on a protected host the stack's own `Host(...)` router outranked it: the challenge page was sent back through the `anubis` forwardAuth middleware and redirected again, and the proof-of-work page was never rendered. The router now has `priority: 10000`. Only paths under `/.within.website/` are affected.
- `authRequestHeaders` now includes `Sec-Ch-Ua` and `Cf-Worker`, which deny rules read. Until now those rules never matched.

### Migration

1. Copy both changes into the live `traefik/config/dynamic/anubis.yml`. Traefik watches the directory, so no restart is needed.
2. If another proxy sits in front of Traefik and is trusted via `forwardedHeaders.trustedIPs`, make it set `X-Real-IP` to the client address (see "Client addresses and proxies" in `anubis/README.md` and `traefik/NGINX.md`).
3. Check with a browser-like request to a challenged path, for example `curl -sI -A 'Mozilla/5.0' https://forgejo.example.com/explore` followed by the `Location` URL: the second response must be Anubis' challenge page, not another `307`.

## 2026-12-05 - Anubis: host rules fixed; new Forgejo access policy; exempt GoToSocial federation

### Affected stacks

- `anubis`
- `forgejo` (any stack routed through the `anubis@file` middleware)
- `gotosocial` (any stack routed through the `anubis@file` middleware)
- `bookwyrm`, if you enabled its optional Anubis rules

### Explanation

**Host and method rules never matched before.** Behind the Traefik `forwardAuth` middleware Anubis evaluates the auth request, so `host` is `anubis:8923` and `method` is always `GET`; only `path` is restored from `X-Forwarded-Uri`. Every `host.matches(...)` rule in the old policy was therefore always false. `policy.yml.dist` now reads `headers["X-Forwarded-Host"]` and `headers["X-Forwarded-Method"]`, so these rules take effect for the first time.

**Forgejo.** See the table in the "Forgejo access policy" section of `anubis/README.md`. Changes that can affect existing clients:

- Alibaba and Huawei Cloud ranges, scanners and listed crawlers are now denied on the API too. Gatus and `Go-http-client` no longer bypass any deny rule.
- Collaboration pages are open to everyone not denied; the API stays open without credentials.
- Source, history, diff, archive and code-search web routes are **denied** to non-browser clients, including `curl`, `Go-http-client`, Gatus and unrecognised User-Agents. Browsers get a proof-of-work. Git over HTTP is unaffected.
- `ChatGPT-User`, `Perplexity-User` and `MistralAI-User` are allowed from their published ranges, only on Forgejo, only `GET`/`HEAD`, not for archives or account pages. `Claude-User` gets the collaboration pages only. These upstream files exist in Anubis v1.28.2; an older image that lacks them fails to start.
- The `forgejo-challenge-deep-history-pages` and `forgejo-challenge-repo-web-ui` rules are gone: Anubis only accepts a solved challenge when the same rule matches both the page and the solve request, so they would answer 403 once host matching works.

**Other fixes.** `obvious-exploit-paths` now denies paths such as `/.git/config` and `/cgi-bin/luci`. Probes whose name could be a Forgejo user or organisation (`solr`, `pma`, `phpmyadmin`, `vendor/phpunit` and the like) are no longer denied on the Forgejo host, so an owner with such a name keeps working. GoToSocial's federation and API endpoints, including the interaction approvals other servers fetch, are exempt from challenges. Writes inside a Forgejo repository and the few `GET` endpoints the page scripts call skip the challenge, so comment preview, star and watch keep working on the open pages.

**BookWyrm.** The optional `bookwyrm-*` rules moved below the deny block, just above `cloudflare-workers`. `keep-internet-working` now sits near the top of the policy, so a BookWyrm block left right after it would precede every deny rule.

**Optional.** `forgejo` has new `traefik_ratelimit` and `traefik_databases_ratelimit` variants. Nothing changes unless you select one.

### Migration

1. Upgrade the Anubis image to v1.27.0 or newer first (`IMAGE_TAG` in `anubis/.env`): older images lack files the new policy imports and fail to start, which breaks every host behind `anubis@file`.
2. Replace the rules in the live `anubis/config/policy.yml` with those of `policy.yml.dist`, keeping their order, and re-apply your own rules. Replace **every** `git\\.domain\\.tld`, `gts\\.domain\\.tld` and, if you use the BookWyrm rules, `books\\.domain\\.tld` with your hostnames: the Forgejo one appears in `forgejo-api`, `forgejo-assistants-scope` and `exploit-paths-outside-forgejo`. If you had enabled the BookWyrm rules, uncomment them again where they now stand instead of carrying over the old block.
3. In rules of your own that use `host` or `method`, switch to `headers["X-Forwarded-Host"]` / `headers["X-Forwarded-Method"]`, guarding the latter with `"X-Forwarded-Method" in headers &&`. Match the host with the pattern from the header of `policy.yml.dist`, which accepts every spelling Traefik routes (upper case, ports, trailing dot). Such rules never matched before and will start matching.
4. If scripts, runners or monitors download from the web `raw/` or `archive/` routes, move them to the API or list their addresses in `forgejo-trusted-automation`.
5. Recreate the container with `docker compose up -d --force-recreate` in the anubis stack. A plain `up -d` keeps the old policy running.

## 2026-11-27 - magnetico-web 0.8.0 Go rewrite; magneticod replaced by magnetico-web-crawler

### Affected stacks

- `magnetico-web`
- `magneticod` (removed)
- `magnetico-web-crawler` (new, replaces `magneticod`)

### Explanation

magnetico-web 0.8.0 replaces the PHP/Symfony application and the separate boramalper `magneticod` crawler. It is a single Go binary in the `skobkin/magnetico-web` image, with subcommands `web`, `ingest`, `crawl` and `migrate`. Torrents are stored in a **new database in a new format**. Accounts are imported by a separate tool, and every setting is a new `MAGNETICO_*` variable. The crawler no longer touches the database: it delivers over authenticated HTTPS to the new `ingest` service, using a per-crawler token. This is a manual, partly irreversible migration; read the upstream [UPGRADE.md](https://git.skobk.in/skobkin/magnetico-web/src/branch/master/UPGRADE.md) and the migration guide it links before doing anything.

Stack changes:

- `magnetico-web` now runs `magnetico-web` (web UI/API) and `magnetico-ingest`, plus a manual `magnetico-cli` service for migration and administration commands.
- It defaults to the Traefik variant: ingest is served on the same host under `/api/ingest/v1`. The localhost-bound ports are 8080 (web) and 8081 (ingest), and the web container port changed from 80 to 8080.
- `IMAGE_VERSION` was renamed to `IMAGE_TAG`. The `logs/` directory and `HOST_USER` were dropped, and a `reports/` directory was added for migration exports.
- `magneticod` is removed. Its replacement `magnetico-web-crawler` runs `magnetico crawl` from the same image on any host and keeps a local queue in `data/`.

### Migration

1. **Before updating this repository on the server**, pin the running PHP deployment to `IMAGE_VERSION=0.7.1` in `magnetico-web/.env`. Both the old and the new stack follow `latest` by default. Once a 0.8.x release moves `latest`, watchtower would otherwise pull the incompatible Go image onto the PHP stack. Until then, `latest` is still PHP, so set `IMAGE_TAG` to a Go release (for example `0.8.0-rc1`) in the new stacks.
2. Follow the upstream migration guide (new database, `migrate torrents`, `migrate users`, verification). Run its commands with `docker compose run --rm magnetico-cli …` as described in [`magnetico-web/README.md`](./magnetico-web/README.md).
3. Recreate `magnetico-web/.env` from the new `.env.dist`; do not carry over the old variables. The default `COMPOSE_VARIANT` is now `traefik`; use `traefik_databases`, `databases` or `default` if needed. Without Traefik, update your own reverse proxy to `127.0.0.1:8080` (web) and `127.0.0.1:8081` (ingest, under `/api/ingest/v1`).
4. Remove the old `magnetico-web/logs/` directory, and `chown 10001:10001 magnetico-web/reports`.
5. Stop and remove the old crawler (`docker compose down` in `magneticod/`), then delete the `magneticod/` directory with its `.env`. Its database settings have no successor.
6. Register the new crawler with `docker compose run --rm magnetico-cli ingest crawler add <name>`. Then set up `magnetico-web-crawler/.env` from `.env.dist`, with `MAGNETICO_CRAWL_INGEST_URL=https://<magnetico-web host>` and the printed token. Run `chown 10001:10001 magnetico-web-crawler/data` and start it. The default UDP port is still `64879`, and remote crawler IPs must be allowed by the magnetico-web Traefik access policy.

## 2026-11-17 - Woodpecker agent: persistent agent config, gRPC TLS variable rename, required agent secret

### Affected stacks

- `woodpecker-agent`

### Explanation

The agent stores its registered identity (agent ID issued by the server) in `/etc/woodpecker/agent.conf`. The stack now mounts `./data` (`HOST_DATA_DIR`) to `/etc/woodpecker` so the file persists across container recreation instead of the agent re-registering as a new agent each time.

Upstream deprecated `WOODPECKER_GRPC_VERIFY` in favor of `WOODPECKER_GRPC_SKIP_VERIFY` — with **inverted semantics**: the old variable now acts as an alias for "skip verification", so an existing `.env` with `WOODPECKER_GRPC_VERIFY=true` silently *disables* TLS certificate verification (also the upstream default for the new variable). The compose file also no longer falls back to a placeholder `WOODPECKER_AGENT_SECRET`; the variable is now required. Additionally, the Docker socket path is overridable via `DOCKER_SOCK_PATH` (default unchanged).

### Migration

1. In `woodpecker-agent/.env`, replace `WOODPECKER_GRPC_VERIFY=true` with `WOODPECKER_GRPC_SKIP_VERIFY=false` to keep certificate verification enabled.
2. Make sure `WOODPECKER_AGENT_SECRET` holds the real agent/system token.
3. If you previously persisted the agent config elsewhere, copy the existing `agent.conf` into `woodpecker-agent/data/` before recreating the container.
4. Run `docker compose up -d` to recreate the agent with the new bind mount.
5. Confirm `woodpecker-agent/data/agent.conf` is created and that logs contain no `could not persist agent config` errors; the agent identity should survive subsequent restarts.

## 2026-11-11 - Telegram LLM Bot 0.23.0: env variables renamed, explicit access policy

### Affected stacks

- `telegram-llm-bot`

### Explanation

The stack keeps tracking `latest`; `.env.dist` was updated for the bot's 0.23.0 release ([upstream UPGRADE.md](https://git.skobk.in/skobkin/telegram-ollama-reply-bot/src/branch/main/UPGRADE.md)), which contains two breaking changes:

- **Every bot env variable was renamed** (config loader migrated to Koanf, `__` is now the path delimiter, e.g. `TELEGRAM_TOKEN` → `BOT__TELEGRAM__TOKEN`). Old names are silently ignored, so an unrenewed `.env` makes the bot run on defaults or fail to boot (e.g. missing token/model). Value parsing is stricter: booleans accept `TRUE`/`1`, and unparseable integers or admin IDs now abort startup instead of falling back silently.
- **Access control is now an explicit policy.** Installs with an empty whitelist (previously "answer everyone") are migrated to `allowlist` and deny all ordinary chats until chats are added or the policy is switched to `allow_all`. Admin DM commands (`/config_*`, `/whitelist_*`, …) were removed in favor of the interactive `/admin` panel.

Also: `LLM_FEATURE_TOOL_USE_MODEL` was removed (already since 0.20.2 — the chat model must support tool calls). New optional features include external MCP tool servers (`MCP__ENABLED`, `MCP__SERVERS__*`), alternative image-recognition back-ends, and `BOT__DM_ADMINS_ONLY`.

### Migration

1. Update `telegram-llm-bot/.env` from the new `.env.dist`, renaming the variables you use:

   | Old | New |
   |---|---|
   | `TELEGRAM_TOKEN` | `BOT__TELEGRAM__TOKEN` |
   | `LLM_BACKEND_OPENAI_COMPAT_BASE_URL` | `LLM__BACKENDS__OPENAI_COMPAT__BASE_URL` |
   | `LLM_BACKEND_OPENAI_COMPAT_API_TOKEN` | `LLM__BACKENDS__OPENAI_COMPAT__API_TOKEN` |
   | `LLM_FEATURE_CHAT_MODEL` | `LLM__FEATURES__CHAT__MODEL` |
   | `LLM_FEATURE_SUMMARIZE_MODEL` | `LLM__FEATURES__SUMMARIZE__MODEL` |
   | `LLM_FEATURE_IMAGE_RECOGNITION_MODEL` | `LLM__FEATURES__IMAGE_RECOGNITION__MODEL` |
   | `PERSISTENT_STORE_PATH` | `PERSISTENT__STORE_PATH` |
   | `BOT_ADMIN_IDS` | `BOT__ADMIN_IDS` |
   | `SEARCH_BACKEND` / `SEARCH_BACKEND_CHAIN` | `SEARCH__BACKEND` / `SEARCH__CHAIN` |
   | `PROVIDER_TAVILY_API_KEY` / `PROVIDER_KAGI_API_KEY` | `PROVIDERS__TAVILY__API_KEY` / `PROVIDERS__KAGI__API_KEY` |
   | `LLM_TOOL_LOOP_MAX_ITERATIONS` | `LLM__TOOL_LOOP_MAX_ITERATIONS` |
   | `STATE_MAX_BYTES` | `STATE__MAX_BYTES` |
   | `STATE_HISTORY_MAX_BYTES` | `STATE__HISTORY_MAX_BYTES` |
   | `STATE_HISTORY_STREAMS_MAX` | `STATE__HISTORY_STREAMS_MAX` |
   | `STATE_IMAGE_CACHE_MAX_BYTES` | `STATE__IMAGE_CACHE_MAX_BYTES` |
   | `STATE_IMAGE_CACHE_TTL` | `STATE__IMAGE_CACHE_TTL` |
   | `LLM_UNCOMPRESSED_HISTORY_LIMIT` | `LLM__UNCOMPRESSED_HISTORY_LIMIT` |
   | `LLM_HISTORY_SUMMARY_THRESHOLD` | `LLM__HISTORY_SUMMARY_THRESHOLD` |
   | `BOT_PROCESSING_TIMEOUT` | `BOT__PROCESSING_TIMEOUT` |
   | `LOG_LEVEL` / `SENTRY_DSN` | `LOG__LEVEL` / `SENTRY__DSN` |

2. Remove `LLM_FEATURE_TOOL_USE_MODEL` if present, and `docker compose pull && docker compose up -d`.
3. If your whitelist was empty, open `/admin` in an admin DM afterwards and either add the chats you serve (Access → Add chat) or confirm the switch to `allow_all`, or the bot will answer no ordinary chats.

## 2026-06-25 - Basic Memory MCP: streamable HTTP transport and persistent index

### Affected stacks

- `mcp-basic-memory`

### Changes

- **Transport.** Container now runs with `--transport streamable-http`
  (default). Required by Codex; OpenCode and Claude Code accept either.
  Override `BASIC_MEMORY_TRANSPORT=sse` for the legacy transport.
- **Index persistence.** `HOST_CONFIG_DIR` is now mounted to
  `/app/data/basic-memory` and `BASIC_MEMORY_CONFIG_DIR=/app/data/basic-memory`
  is set in the compose file, so the SQLite index (`memory.db`),
  `config.json`, `watch-status.json`, and `.bmignore` actually live on
  the host path. The implicit `main` project (from upstream's
  `BASIC_MEMORY_HOME=/app/data/basic-memory`) shares the same path.

### Migration

1. `cd mcp-basic-memory && docker compose up -d --force-recreate`.
2. Wipe the old config and re-register each on-disk project. The
   upstream image sets `BASIC_MEMORY_PROJECT_ROOT=/app/data`, so any
   registrations from a previous layout (paths without the `/app/data/`
   prefix) are rejected — start clean:

   ```shell
   cd mcp-basic-memory
   rm -rf "${HOST_CONFIG_DIR:-./config}"/*
   docker compose up -d --force-recreate
   for d in "${HOST_MEMORY_DIR:-./memory}"/*/; do
     [ -d "$d" ] || continue
     name=$(basename "$d")
     docker compose exec mcp-basic-memory basic-memory project add "$name" "/app/data/$name"
   done
   docker compose exec mcp-basic-memory basic-memory reindex --full
   ```

## 2026-06-12 - Abandoned stacks removed

### Affected stacks

- `drone`
- `drone-runner`
- `homer`
- `magnetico-web-telegram`
- `open-streaming-platform`
- `shinobi`
- `proxy-mtproto`
- `duplicati`
- `metube`
- `shadowsocks-client`
- `v2fly-client`

### Explanation

These stacks were marked abandoned (⏸) in the README and have been removed per #274. Drone and Drone Docker Runner were already replaced by Woodpecker CI in this repository. magnetico-web-telegram was superseded by newer magnetico-web. Homer, Open Streaming Platform, Shinobi, and Metube have dormant upstream projects. proxy-mtproto is replaced by `proxy-socks5` or external Rust MTProto proxies. Duplicati, Shadowsocks Client, and V2Fly Client were marked abandoned with no current operator use.

`folding-at-home` is now marked abandoned (⏸) but kept in the repository.

### Migration

1. For each removed stack currently running: `cd <stack> && docker compose down` and archive or remove the stack's `data/` directory manually.
2. Drone users should already be on Woodpecker (`woodpecker/`, `woodpecker-agent/`). Disable the Drone server and runner containers and remove any DNS or reverse-proxy entries pointing at them.
3. magnetico-web-telegram users can remove the bot and use magnetico-web directly.
4. proxy-mtproto users should switch to `proxy-socks5` (HTTP/SOCKS5) or a maintained MTProto proxy image.
5. v2fly-client users should switch to the `mihomo` stack (same default SOCKS, HTTP, and TProxy host ports).
6. No other operator action is required; the repo's CI now validates one fewer compose file per stack.

## 2026-06-11 - Webhook.site replaced by WebHook Tester

### Affected stacks

- `webhooksite`
- `webhook-tester`

### Explanation

The multi-container Webhook.site stack has been removed and replaced by the single-container WebHook Tester stack. The new stack stores sessions and captured requests on the filesystem under `webhook-tester/data` by default and listens on localhost port `8414`.

Existing Webhook.site sessions and Redis data are not compatible with WebHook Tester and cannot be migrated automatically.

### Migration

1. Stop the old stack with `cd webhooksite && docker compose down`.
2. Archive or remove the old `webhooksite/data` directory manually after confirming it is no longer needed.
3. Change to `webhook-tester`, copy `.env.dist` to `.env`, and review the UID/GID and storage settings.
4. Update local integrations and bookmarks from port `8391` to `8414`.
5. When using Traefik for webhook providers outside the private network, explicitly set `TRAEFIK_ACCESS_POLICY=public-access@file` and configure `PUBLIC_URL_ROOT`.
6. Start the new stack with `docker compose up -d`.

## 2026-06-05 - qBittorrent resource limits added

### Affected stacks

- `qbittorrent`

### Explanation

The qBittorrent stack now has configurable Compose resource limits. By default, the container is limited to 4 CPUs and 4 GB of memory through `CPU_LIMIT` and `MEMORY_LIMIT` in `.env`.

## 2026-05-18 - Telegram LLM Bot 0.20.0 configuration update

### Affected stacks

- `telegram-llm-bot`

### Explanation

The stack now targets `skobkin/telegram-llm-bot:0.20.0`, mounts persistent data at `/data`, and uses the bot's new OpenAI-compatible LLM, SQLite, state-limit, tool-use, and optional search environment variables. The old `OPENAI_API_*` and `MODEL_*` variables were replaced by `LLM_BACKEND_OPENAI_COMPAT_*` and `LLM_FEATURE_*` variables.

External network membership is now optional. The default variant uses only the stack-local Docker network; set `COMPOSE_VARIANT=ai_tools`, `COMPOSE_VARIANT=proxy`, or `COMPOSE_VARIANT=ai_tools_proxy` when the bot needs those external networks.

### Migration

1. Copy the new variables from `telegram-llm-bot/.env.dist` into the local `telegram-llm-bot/.env`.
2. Replace `IMAGE_VERSION` with `IMAGE_TAG`.
3. Set `COMPOSE_VARIANT=`
   - `ai_tools` if the bot uses repo-local `llama-swap` or `ollama`.
   - `proxy` if the bot needs the external `proxy` network.
   - `ai_tools_proxy` if both external networks are needed.
4. Replace `OPENAI_API_BASE_URL` with `LLM_BACKEND_OPENAI_COMPAT_BASE_URL`.
5. Use `http://llama-swap:8080/v1` for the repo-local llama-swap stack, or `http://ollama:11434/v1` for the repo-local Ollama stack.
6. Replace `OPENAI_API_TOKEN` with `LLM_BACKEND_OPENAI_COMPAT_API_TOKEN`.
7. Replace `MODEL_TEXT_REQUEST` with `LLM_FEATURE_CHAT_MODEL`.
8. Replace `MODEL_SUMMARIZE_REQUEST` with `LLM_FEATURE_SUMMARIZE_MODEL`.
9. Remove old prompt/persona env variables; they are now seeded into SQLite and managed through Telegram admin DMs.
10. Set `BOT_ADMIN_IDS` if admin controls are needed.
11. Recreate the container.

## 2026-05-15 - Speedtest Rust image refresh

### Affected stacks

- `speedtest`

### Explanation

The stack now uses the maintained LibreSpeed Rust image (`ghcr.io/librespeed/speedtest-rust`) instead of the old `adolfintel/speedtest` image. The Compose file also supports overriding `IMAGE_TAG`, `HTTP_BIND_ADDR`, `HTTP_BIND_PORT`, and `HOST_CONFIG_FILE` from `.env`.

### Migration

Copy new variables from `speedtest/.env.dist` into the local `speedtest/.env`, copy `speedtest/config/configs.toml.dist` to `speedtest/config/configs.toml`, review the Rust backend settings, and recreate the container. The default template sets `database_type = "none"`; uncomment the SQLite option if local telemetry/statistics storage is needed. SQLite data is stored under `HOST_DATA_DIR` (`./data` by default).

## 2026-05-15 - Authelia SSO and shared Redis network support

### Affected stacks

- `authelia`
- `redis`
- `traefik`

### Explanation

Authelia was added as an optional SSO portal and Traefik forward-auth provider. Traefik's `public-access.yml.dist` now also defines `public-auth-access@file` for services that want Authelia in front of public routes, and the Traefik dashboard middleware chain can be overridden with `TRAEFIK_DASHBOARD_MIDDLEWARES`.

The shared `redis` stack now joins the external `databases` network by default so stacks such as Authelia can use it as `redis:6379` for optional session storage.

### Migration

Create the external `databases` network before starting `redis` if it does not already exist. For Traefik SSO, copy `traefik/config/dynamic/public-access.yml.dist` to `traefik/config/dynamic/public-access.yml`, start the Authelia stack on the same `traefik` network, and set protected services to `TRAEFIK_ACCESS_POLICY=public-auth-access@file`.

## 2026-05-13 - Traefik default access policy added

### Affected stacks

- `traefik`
- all stacks using `COMPOSE_VARIANT=traefik` or a combined Traefik variant

### Explanation

Traefik routers now apply `${TRAEFIK_ACCESS_POLICY:-default-access@file}` before their stack-specific middlewares. This centralizes the default private/public access decision in the Traefik file-provider config while still allowing per-stack overrides such as `TRAEFIK_ACCESS_POLICY=public-access@file`.

### Migration

Copy `traefik/config/dynamic/default-access.yml.dist` to `traefik/config/dynamic/default-access.yml`, then edit the live file and leave exactly one `default-access` definition uncommented. Use the private LAN allow-list example for private-by-default routing, or the public example if your existing routers should remain reachable from any IPv4 or IPv6 source.

For a stack that should be public while the shared default stays private, copy `traefik/config/dynamic/public-access.yml.dist` to `traefik/config/dynamic/public-access.yml` and set `TRAEFIK_ACCESS_POLICY=public-access@file` in that stack's `.env`.

## 2026-05-13 - qBittorrent networking simplified

### Affected stacks

- `qbittorrent`

### Explanation

`network_mode` is now hardcoded to `host`. The overridable `NETWORK_MODE` variable was removed. Host networking is required for qBittorrent to discover local peers properly.

### Migration

Remove `NETWORK_MODE=bridge` from your local `.env` if present. The stack now always runs with `network_mode: host`.

## 2026-05-12 - ESPHome networking hardened to host mode

### Affected stacks

- `esphome`

### Explanation

`network_mode` is now hardcoded to `host` and the overridable `NETWORK_MODE` variable has been removed. The container must always run in host networking mode to properly look for devices in the same network.

### Migration

Existing `.env` files that set `NETWORK_MODE=bridge` will silently be ignored — the stack now runs with `network_mode: host` regardless. Remove the `NETWORK_MODE` line from your local `.env` if present.

## 2026-05-12 - Emby WEBUI_BIND_ADDR now defaults to 127.0.0.1

### Affected stacks

- `emby`

### Explanation

`WEBUI_BIND_ADDR` default changed from `0.0.0.0` to `127.0.0.1`. The web UI will no longer bind to all interfaces on first start unless explicitly configured otherwise.

### Migration

To retain the old behavior, set `WEBUI_BIND_ADDR=0.0.0.0` in your local `.env`. If you plan to use Traefik with `COMPOSE_VARIANT=traefik`, the `127.0.0.1` default is recommended and no change is needed.

## 2026-05-02 - Traefik HTTP/3 enabled

### Affected stacks

- `traefik`

### Explanation

The shared Traefik `websecure` entrypoint now enables HTTP/3 by default and publishes UDP on the HTTPS port. Existing TCP HTTP and HTTPS behavior is unchanged.

### Migration

Allow UDP traffic to `HTTPS_UDP_BIND_PORT` if clients should use HTTP/3. If another service already owns that UDP port, change `HTTPS_UDP_BIND_PORT` or disable HTTP/3 in the local Traefik environment before recreating the stack.

## 2026-05-02 - Optional shared on-host database network added

### Affected stacks

- `castopod`
- `forgejo`
- `gotosocial`
- `hedgedoc`
- `magneticod`
- `magnetico-web`
- `miniflux`
- `synapse`
- `tg-rss-bot`
- `woodpecker`

### Explanation

These stacks can now opt into the shared external `databases` Docker network with `COMPOSE_VARIANT=databases`. Stacks that also support Traefik can use `COMPOSE_VARIANT=traefik_databases` to enable both optional network attachments.

The shared network is intended for bare-metal databases running on the Docker host and can also be used by shared database containers.

The default variants are unchanged and do not require the `databases` network.

### Migration

For a bare-metal host database, create the shared network with a stable gateway, for example `docker network create --subnet 172.30.10.0/24 --gateway 172.30.10.1 databases`. Make the database listen on `172.30.10.1`, allow clients from `172.30.10.0/24`, set the affected stack to `COMPOSE_VARIANT=databases` or `COMPOSE_VARIANT=traefik_databases`, and update the stack database host or DSN to use `172.30.10.1`.

For a shared database container, attach the database container to the `databases` network and use the database container name in the stack database host or DSN.
