## 2026-12-22 - Immich v4 with PostgreSQL 19

### Affected stacks

- `immich`

### Explanation

The stack now follows the upstream `v4.0.1` Compose files. The local
customizations stay: Traefik variant, bind address and port, DB sharing mode,
bind-mounted model cache, log rotation and `unless-stopped`. See the upstream
[v4 migration guide](https://immich.app/blog/v4-migration) for all changes.

Changes from Immich v4:

- **Immich v4.** The server and ML images default to the `v4` tag. A
  `release` tag is no longer used, so the next major version is not pulled
  without notice. Mobile apps must be v3 or newer: update them before the
  server.
- **PostgreSQL 19 with VectorChord 1.5.0.** The database image moves from
  `14-vectorchord0.4.3` to upstream's `19-vectorchord1.5.0`, digest-pinned.
  This image does not start on an existing PostgreSQL 14-18 data directory:
  it stops with "A new cluster is not created next to an existing one" and
  leaves the data untouched. Existing databases are upgraded once with the
  `19-vectorchord1.5.0-upgrade` image (see Migration). It runs `pg_upgrade`
  into `<DB_DATA_LOCATION>/19` and moves the old cluster to
  `<DB_DATA_LOCATION>/14.bak`. It drops the `vchord` extension and its vector
  indexes from the old cluster first, so `14.bak` alone is not a rollback
  point; Immich recreates the extension and indexes on its next start. The
  copy needs free space for a second copy of the database.
- **Server cache mount.** `immich-server` mounts `CACHE_LOCATION` (default
  `./cache`) at `/cache`, for reverse geocoding data. The data is re-downloaded
  when missing; fast local storage is best.
- **Valkey digest** refreshed for the same `valkey/valkey:9` tag.
- **Security headers on by default.** `IMMICH_HELMET_FILE` now defaults to
  `true`: the server sends CSP, HSTS and frame headers. Embedding the web app
  in a page of another origin and custom map styles from other hosts are
  blocked until allowed in a custom helmet file.
- **Layered configuration.** Every system setting can be set with an
  `IMMICH_CONFIG_*` variable; such settings become read-only in the web UI.
  `IMMICH_LOG_LEVEL`, `IMMICH_MACHINE_LEARNING_ENABLED` and
  `IMMICH_MACHINE_LEARNING_URL` are deprecated in favour of
  `IMMICH_CONFIG_LOGGING_LEVEL`, `IMMICH_CONFIG_MACHINE_LEARNING_ENABLED` and
  `IMMICH_CONFIG_MACHINE_LEARNING_URLS`; they still work.

Changes to the stack layout (already in place if you ran this stack's v3.4.2
configuration):

- **Redis replaced with Valkey.** `redis:6.2-alpine` becomes upstream's
  digest-pinned `valkey/valkey:9`. The service keeps the name `redis` and has
  no persistent volume, so there is no data to migrate: only queue and cache
  state is lost when it is recreated.
- **`HWACCEL_ML` now selects the ML image too.** Each backend in
  `hwaccel.ml.yml` sets its own hardware-specific tag (`-armnn`, `-cuda`,
  `-rocm`, `-openvino`, `-rknn`; `openvino-wsl` uses `-openvino`). Before,
  `HWACCEL_ML` only added devices and always ran the CPU image.
  `ML_IMAGE_TAG`, when set, replaces the whole ML tag, suffix included.
- **New ML backends:** `rocm` (AMD GPU) and `rknn`
  (Rockchip NPU). `openvino` and `openvino-wsl` no longer pass USB devices
  through, and `openvino-wsl` no longer mounts `/dev/dri`, matching upstream.
- **ML model revision `v2`.** `MACHINE_LEARNING_MODEL_REVISION` defaults to
  `v2`, upstream's v4 default, for lower memory usage and better performance.
  On first use the ML service downloads the `v2` exports into a `v2/`
  subdirectory of each model's cache directory. Set it to `main` to keep the
  old exports.
- **No published port in the `traefik` variant.** With
  `COMPOSE_VARIANT=traefik` the server is reachable only through Traefik;
  `BIND_ADDRESS:BIND_PORT` (default `127.0.0.1:2283`) is published only in
  the `default` variant.
- **Hardware transcoding in the `default` variant.** `HWACCEL_TRANSCODING`
  used to apply only with `COMPOSE_VARIANT=traefik`; it now applies in both
  variants, so a value that had no effect in the `default` variant now adds
  its devices. `vaapi-wsl` also gains `/dev/dxg`.
- **Media mount path.** The upload volume is mounted at `/data` instead of
  `/usr/src/app/upload` (upstream v3 layout). The host-side `UPLOAD_LOCATION`
  is unchanged and no files move. On the first start Immich detects the new
  location and rewrites the file paths stored in the database from
  `/usr/src/app/upload` to `/data` (logged as "performing an automatic
  migration of file paths"). Detection is skipped when `IMMICH_MEDIA_LOCATION`
  is set, and Immich keeps the old path when both `/data` and
  `/usr/src/app/upload` exist in the container.
- **Healthchecks** are enabled for `immich-server`, `immich-machine-learning`
  and `database`, as upstream does.

### Migration

Steps marked *(old stack)* apply only when coming from the previous
`release`-tagged configuration of this stack; skip them if you ran its v3.4.2
configuration.

1. Update the Immich mobile apps to v3 or newer.
2. Stop the stack (`docker compose down` in `immich/`) and back up the
   database: copy the whole `DB_DATA_LOCATION` directory while it is stopped.
   Keep this backup until v4 runs well: the upgrade changes the old cluster
   too (see above). Make sure the disk holding `DB_DATA_LOCATION` has free
   space for a second copy of it.
3. *(old stack)* In `.env`, remove `IMMICH_MEDIA_LOCATION` if it is set to
   `/usr/src/app/upload`. In a `docker-compose.override.yml`, move any mounts
   under `/usr/src/app/upload/...` to `/data/...`.
4. *(old stack)* Check the hardware acceleration settings in `.env`:
   - `HWACCEL_TRANSCODING` now takes effect in the `default` variant too.
     Unset it if the host does not have that device or runtime, or the server
     container fails to start.
   - `HWACCEL_ML` now also selects the hardware-specific ML image, which is
     much larger than the CPU image. Unset it if you do not use that backend.
     If `ML_IMAGE_TAG` carries a suffix (`${IMMICH_VERSION}-cuda`), remove it
     and let `HWACCEL_ML` pick the image.
   - For `HWACCEL_ML=rocm`, set `VIDEO_GROUP_ID` to the host `video` group
     GID (`getent group video | cut -d: -f3`) if the container cannot open
     `/dev/kfd`.
5. *(old stack)* With `COMPOSE_VARIANT=traefik`, anything that used the host
   port (`127.0.0.1:2283` by default), such as a backup or sync script on the
   host, must go through the Traefik hostname instead, or switch to
   `COMPOSE_VARIANT=default`.
6. In `.env`, set `IMMICH_VERSION=v4` (or a `v4.x.y` release), and set
   `CACHE_LOCATION` if the server cache should not live in `./cache`. If you
   override images, use the `IMAGE_REPO`, `ML_IMAGE_REPO`, `REDIS_IMAGE_REPO`
   and `DB_IMAGE_REPO` names. Remove any `DB_IMAGE_TAG` that points to a
   PostgreSQL 14 image.
7. Upgrade the database. Add `DB_IMAGE_TAG=19-vectorchord1.5.0-upgrade` to
   `.env`, then start only the database and follow its log:

   ```shell
   cd immich
   docker compose pull
   docker compose up -d database
   docker compose logs -f database
   ```

   Wait for "Major upgrade 14 -> 19 complete" and "database system is ready
   to accept connections". If the container stops instead, keep it stopped
   and read the log: an interrupted upgrade is retried on the next start.
8. Remove `DB_IMAGE_TAG` from `.env` again and start the whole stack while
   no clients are uploading:

   ```shell
   docker compose up -d
   ```

   Check the server log: it recreates the vector indexes and, for the old
   stack, migrates the file paths to `/data`. The ML service downloads the
   `v2` models on first use, so it needs internet access.
9. Check search, faces and recent uploads. Then delete
   `<DB_DATA_LOCATION>/14.bak` and, when you no longer need it, the backup
   from step 2.
10. If Immich is embedded in another site or uses custom map styles, allow
    them in a custom helmet file, or set `IMMICH_HELMET_FILE=false`.
11. Optional: after the ML service has downloaded the `v2` models, remove the
    old model files. In `MODEL_CACHE_LOCATION`, each model lives in
    `<task>/<model>/`. Delete the files there, but keep the `v2/` subdirectory
    and the other top-level directories.

## 2026-12-17 - Hindsight 1.x

### Affected stacks

- `hindsight`

### Explanation

The default image tag moves from `0.9` to `1`; the image stays `ghcr.io/vectorize-io/hindsight`. An existing `.env` with `IMAGE_TAG=0.9` stays on 0.9 until you change it; without `IMAGE_TAG`, the next `docker compose up` upgrades to 1.x.

Database migrations run automatically on the first 1.x start and need no manual SQL. The embedded PostgreSQL major version stays 18. There is no downgrade: 0.9 starts against a migrated database with only a warning, so rolling back means restoring a backup.

The stack now sets these in Compose, and each can be overridden in `.env`:

- `HINDSIGHT_API_EMBEDDINGS_LOCAL_MODEL=BAAI/bge-small-en-v1.5` and `HINDSIGHT_API_RERANKER_LOCAL_MODEL=cross-encoder/ms-marco-MiniLM-L-6-v2`, the models used so far. Upstream's default reranker is now `hindsight-ai/hs-rerank-1`.
- `HINDSIGHT_API_LLM_TIMEOUT=120`, the previous default. Without it, reflect would time out after 30 seconds.
- `HINDSIGHT_API_ENABLE_KB=false`. Knowledge banks are new and on by default upstream.

The healthcheck no longer uses `curl`, which the image dropped, the stop grace period is 75 seconds, and Traefik now routes `/version` to the API.

The stack now mounts `HOST_MODELS_DIR` (default `./models`) as the Hugging Face cache, because the 1.x image does not contain the reranker model above. The directory must be writable by UID/GID 1000, **even if you stay on 0.9**. The first start downloads the local models in use into it (about 220 MB for both, about 90 MB for the reranker alone if embeddings come from an external provider), and the API does not start without them.

With external embeddings, 1.x also sends up to 8 embedding requests at once where 0.9 sent the batches of one call in turn, and the `openai` provider now gives up on a request after a fixed 60 seconds. For a slow or CPU-only server, set `HINDSIGHT_API_EMBEDDINGS_MAX_CONCURRENT_REQUESTS=1`, and lower `HINDSIGHT_API_EMBEDDINGS_OPENAI_BATCH_SIZE` (default 100) if requests still time out.

Changes for API and MCP clients:

- `GET .../mental-models` returns metadata only by default; request `detail=content` or `detail=full` for the text.
- The deprecated bank `profile` and `background` endpoints are removed.
- MCP knowledge page tools are renamed: `get_knowledge_base_tree` → `get_page_tree`, `search_knowledge_base` → `search_pages`, `get_knowledge_page` → `get_page`, `create_knowledge_folder` → `create_page_folder`, `create_knowledge_page` → `create_page`, `update_knowledge_node` → `update_page_node`, `delete_knowledge_node` → `delete_page_node`. Old names still run until 2.x but are no longer listed, so update per-tool permission rules.
- MCP `recall` sends each distinct `context` once, in a top-level `contexts` map; results refer to it by `context_ref` instead of carrying `context`. HTTP recall is unchanged.
- New bank and mental model IDs cannot contain `/`, and new bank IDs cannot start with `_`. Existing ones are not re-checked.

Behavior changes left at upstream defaults:

- Recall detects dates with `text2date`; `HINDSIGHT_API_QUERY_ANALYZER=dateparser` restores the previous parser.
- `HINDSIGHT_API_ENTITY_TRGM_SIMILARITY_THRESHOLD` rose from `0.15` to `0.3`.
- Reflect uses structured output instead of native tool calls, held to a strict schema unless `HINDSIGHT_API_LLM_STRICT_SCHEMA_REFLECT=false`.
- Default LLM models changed for several providers.

These variables are no longer supported: `HINDSIGHT_API_LLM_STRUCTURED_OUTPUT_FORCED_TOOL`, `HINDSIGHT_API_LLM_SUPPORTS_MAX_ITEMS`, `HINDSIGHT_API_MENTAL_MODEL_REFRESH_CONCURRENCY`, `HINDSIGHT_API_REFLECT_PROMPT_CACHE_ENABLED`, `HINDSIGHT_API_WEBHOOK_DELIVERY_POLL_INTERVAL_SECONDS`, `HINDSIGHT_API_EMBEDDINGS_LOCAL_ALLOW_MPS`, `HINDSIGHT_API_RERANKER_LOCAL_ALLOW_MPS`.

### Migration

1. If `hindsight/.env` has no `IMAGE_TAG`, add `IMAGE_TAG=0.9` before recreating the container, so the backup is taken before any migration.
2. Back up as described in [`hindsight/README.md`](./hindsight/README.md#backup-and-restore): stop the stack and archive the data directory and `.env`.
3. Check that `HINDSIGHT_API_LLM_MODEL` is set, as well as the model of every operation-specific LLM you configured. Remove the unsupported variables listed above.
4. In `hindsight/`, run `sudo chown -R 1000:1000 models` (or the directory set in `HOST_MODELS_DIR`) and make sure the host can reach `huggingface.co`. Do this before any `docker compose up` with the updated stack.
5. In `.env`, set `IMAGE_TAG=1` (or `1.3`).
6. Run `docker compose pull && docker compose up -d`, then watch `docker compose logs -f` until the migrations finish. On a large instance that needs more than 300 seconds, set `HINDSIGHT_API_STARTUP_WAIT_SECONDS` higher first.
7. Check that `GET /version` reports 1.x, run a recall and a reflect, and update clients affected by the changes above.

## 2026-12-13 - mastodon-fe-gts stack removed

### Affected stacks

- `mastodon-fe-gts` (removed)

### Explanation

The Masto-FE GTS stack (`skobkin/masto-fe-gts-forced-instance`) is no longer maintained in this repository and has been removed.

### Migration

1. Stop and remove the container: run `docker compose down` in `mastodon-fe-gts/` before pulling this change. If you already pulled it, the compose file is gone, so run `docker compose -p mastodon-fe-gts down` instead.
2. Delete the `mastodon-fe-gts/` directory with its `.env` and `config/config.js`. If a reverse proxy routed to port `8398`, remove that route.

## 2026-12-12 - telegram-llm-bot 0.35.0: non-root container, runtime settings moved to the database

### Affected stacks

- `telegram-llm-bot`

### Explanation

Bot 0.35.0 runs as uid/gid `10001` instead of root. A data directory written by an older image is owned by root, so the bot stops at boot with `persistent store is not writable`. The stack follows `latest` by default, so watchtower or a plain `docker compose pull` brings in 0.35.0 and the bot fails at boot until the data directory is handed over. The stack now sets `user: "${PUID:-10001}:${PGID:-10001}"` and `stop_grace_period: 30s`.

Most runtime settings moved from environment variables to the bot's database and the admin menu. On the first 0.35.0 start the database migration imports the current values of these variables once, then ignores them and warns about each one still set: `LLM__FEATURES__*__MODEL`, `LLM__TOOL_LOOP_MAX_ITERATIONS`, `LLM__UNCOMPRESSED_HISTORY_LIMIT`, `LLM__HISTORY_SUMMARY_THRESHOLD`, `BOT__PROCESSING_TIMEOUT`, `LLM__IMAGE_RECOGNITION_ENABLED`, `LLM__IMAGE_RECOGNITION__RECOGNIZER`, `SEARCH__BACKEND`, `SEARCH__CHAIN` and the other variables listed in the upstream [UPGRADE.md](https://git.skobk.in/skobkin/telegram-ollama-reply-bot/src/branch/main/UPGRADE.md). `LOG__LEVEL` is imported the same way but is not named in that warning. They were removed from `.env.dist`. A missing chat model no longer stops the boot; the bot waits until one is selected.

New optional `traefik`, `traefik_ai_tools`, `traefik_proxy` and `traefik_ai_tools_proxy` variants serve the new web admin UI and health check through Traefik. The existing variants are unchanged.

### Migration

1. Keep the retired variables in `telegram-llm-bot/.env` for the first 0.35.0 start, so that the migration imports their values.
2. Stop the bot and hand the data directory to the new user: `sudo chown -R 10001:10001 telegram-llm-bot/data` (or your `HOST_DATA_DIR`). To keep running as root instead, set `PUID=0` and `PGID=0` in `.env`.
3. If you pinned an older `IMAGE_TAG` in `.env`, set it to `latest` or `0.35.0`. Start the bot with `docker compose pull && docker compose up -d` and check the log.
4. Make sure `BOT__ADMIN_IDS` is set and check 🌍 Global settings in `/admin`. Then remove the variables named in the startup warning, and `LOG__LEVEL`, from `.env`.
5. Optional: to use the web admin UI, follow the "Web admin UI via Traefik" section of [`telegram-llm-bot/README.md`](./telegram-llm-bot/README.md).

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