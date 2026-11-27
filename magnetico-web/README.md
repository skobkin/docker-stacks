# magnetico-web

Private, self-hosted search engine for torrents discovered on the BitTorrent DHT (magnetico-web 0.8.0+, Go).

One image (`skobkin/magnetico-web`, runs as UID/GID `10001`) holds the `magnetico` binary; this stack runs it three ways:

| Service | Command | Purpose |
|---|---|---|
| `magnetico-web` | `web` | Web UI, JSON API v2, RSS feeds, magnet links (container port 8080) |
| `magnetico-ingest` | `ingest` | Receives torrents from crawlers over authenticated HTTP and stores them in PostgreSQL (container port 8081) |
| `magnetico-cli` | any | Manual one-off migration and administration commands; never started by `docker compose up` (`cli` profile) |

The crawler is a separate stack, [`magnetico-web-crawler`](../magnetico-web-crawler/), which can run on this or another host.

- [Git](https://git.skobk.in/skobkin/magnetico-web)
- [UPGRADE.md](https://git.skobk.in/skobkin/magnetico-web/src/branch/master/UPGRADE.md)
- [Container guide](https://git.skobk.in/skobkin/magnetico-web/src/branch/master/docs/container.md)
- [Web deployment](https://git.skobk.in/skobkin/magnetico-web/src/branch/master/docs/web-deployment.md)
- [Crawler and ingest](https://git.skobk.in/skobkin/magnetico-web/src/branch/master/docs/crawler.md)

## Upgrading from the PHP version (0.7.x)

0.8.0 is a manual, backward-incompatible migration into a **new** database. Do not point this stack at the old databases or reuse the old `.env`. Follow upstream [`docs/migration_0.8.0.md`](https://git.skobk.in/skobkin/magnetico-web/src/branch/master/docs/migration_0.8.0.md); the migration commands run through `magnetico-cli` (see below). Repository-level notes are in [UPGRADE.md](../UPGRADE.md).

## Setup

Prerequisites:

- PostgreSQL with `fsync=on` (ingest refuses to start otherwise) and an empty database for 0.8.0. Reach it through the `databases` network (`COMPOSE_VARIANT=traefik_databases`, see [_docs/databases_network.md](../_docs/databases_network.md)) or through `host.docker.internal`, which is mapped to the Docker host for all services.
- For the default Traefik variant: the external `traefik` network ([_docs/traefik_network.md](../_docs/traefik_network.md)) and a running Traefik stack.

```shell
# 1. Environment file: set TRAEFIK_HOST, MAGNETICO_WEB_PUBLIC_URL and both database URLs.
cp .env.dist .env
nano -w .env

# 2. Reports directory for the CLI (a bind mount must be writable by 10001, or by PUID/PGID).
sudo chown 10001:10001 reports

# 3. Initialise the schemas once (non-destructive and idempotent; they refuse a legacy or
#    incompatible schema). MAGNETICO_MIGRATE_DATABASE is an owner/admin role of the database.
docker compose run --rm -e MAGNETICO_MIGRATE_DATABASE magnetico-cli migrate schema-init
docker compose run --rm -e MAGNETICO_MIGRATE_DATABASE magnetico-cli migrate web-schema-init
docker compose run --rm -e MAGNETICO_MIGRATE_DATABASE magnetico-cli migrate ingest-schema-init
# Optional: ingestion statistics for the admin section.
docker compose run --rm -e MAGNETICO_MIGRATE_DATABASE magnetico-cli migrate stats-schema-init

# 4. Start web and ingest.
docker compose up -d
```

`-e MAGNETICO_MIGRATE_DATABASE` without a value passes the variable from your shell (`export MAGNETICO_MIGRATE_DATABASE='postgres://…'`), so the admin DSN does not have to be stored in `.env`. Setting it in `.env` works too.

When migrating from 0.7.x, run the steps of the upstream migration guide instead of step 3: `migrate torrents` and `migrate users` must run between `web-schema-init` and `ingest-schema-init`, and ingest must not start before the torrent import is complete.

Without Traefik, set `COMPOSE_VARIANT=default` (or `databases`): web is published on `127.0.0.1:8080` and ingest on `127.0.0.1:8081`. Put your own TLS-terminating reverse proxy in front of both: the web service needs an `https://` public URL and crawlers accept only `https://` ingest URLs.

## Administration

All administrative commands run in the one-off CLI container, which gets the same `.env` and networks as the services:

```shell
# Register a crawler; the id and its token (mgc_…) are printed ONCE. Give the token to that crawler.
docker compose run --rm magnetico-cli ingest crawler add my-crawler
docker compose run --rm magnetico-cli ingest crawler list
docker compose run --rm magnetico-cli ingest crawler rotate-token my-crawler

# Accounts (prints single-use setup links built from MAGNETICO_WEB_PUBLIC_URL).
docker compose run --rm magnetico-cli web user add alice
docker compose run --rm magnetico-cli web user set-role alice admin
docker compose run --rm -it magnetico-cli web user set-password alice
docker compose run --rm magnetico-cli web user invite add alice --count 3
docker compose run --rm magnetico-cli web tracker list
```

Run `docker compose run --rm magnetico-cli --help` (or `<command> --help`) for the full list. Command details: [web-deployment.md §5](https://git.skobk.in/skobkin/magnetico-web/src/branch/master/docs/web-deployment.md#5-administrator-commands-w2) and [crawler.md §3](https://git.skobk.in/skobkin/magnetico-web/src/branch/master/docs/crawler.md#3-register-crawlers-and-distribute-their-credentials).

After `migrate …` is finished, remove `MAGNETICO_MIGRATE_DATABASE` and the `MAGNETICO_MIGRATION_*` source DSNs from `.env` if you put them there: `env_file` passes them to the web and ingest containers too.

## Traefik notes

- The web UI and the ingest API share `TRAEFIK_HOST`. The ingest router matches `PathPrefix(/api/ingest/v1)` with a higher priority. Crawlers therefore use `MAGNETICO_CRAWL_INGEST_URL=https://<TRAEFIK_HOST>`.
- Both routers use `TRAEFIK_ACCESS_POLICY`. With a private `default-access` allow-list, add the public IPs of remote crawlers to it, or use another policy. The web UI has its own authentication, but those IPs can then reach its login page too.
- Do not attach a body-size middleware below 17 MiB: the largest ingest batch is 17 MiB.
- Searches may run for `MAGNETICO_WEB_SEARCH_TIMEOUT` (60s) plus 10s of writing. Upstream asks for at least 90s of proxy upstream response/idle timeouts. This stack does not change Traefik's timeouts; check the defaults of your Traefik version if long searches are cut. See [web-deployment.md §3](https://git.skobk.in/skobkin/magnetico-web/src/branch/master/docs/web-deployment.md#3-reverse-proxy-timeouts).
- RSS feed URLs, invitation, setup and reset links, and the `Authorization` header carry credentials. Keep Traefik's access log off (the Traefik stack default), or drop `RequestPath` and all headers from it (`redact` does not work for the path).
- Set `MAGNETICO_WEB_TRUSTED_PROXIES` (and `MAGNETICO_INGEST_TRUSTED_PROXIES`) to the Traefik network subnet so that rate limits and crawler addresses use the real client IP.

## Health and shutdown

- `magnetico-web` has a healthcheck on `/readyz` (process ready and PostgreSQL reachable).
- `magnetico-ingest` has no health endpoint; its healthcheck only checks that the TCP port is open.
- Both stop gracefully on `docker compose stop` (grace periods 45s and 60s).
- Containers run with a read-only root filesystem, no capabilities and `no-new-privileges`. Memory limits and `GOMEMLIMIT` follow the upstream recommendations and can be tuned in `.env`.
