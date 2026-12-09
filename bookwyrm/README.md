# BookWyrm

Federated social reading: shelves, reading goals, reviews and quotes, talking ActivityPub to other BookWyrm instances and to Mastodon-compatible servers.

- Source: <https://codeberg.org/bookwyrm-social/bookwyrm> (moved from GitHub after v0.10.2)
- Docs: <https://docs.joinbookwyrm.com/>
- Image: `ghcr.io/bookwyrm-social/bookwyrm`

Upstream deploys by cloning the repository and building the image with its own Compose file. This stack uses the prebuilt image instead, so no source checkout is needed. The files the image does not contain (nginx config, Compose wiring) live here.

## Services

| Service | Purpose |
|---|---|
| `nginx` | The only entry point. Serves `/static/` and `/images/` from the shared data dirs, rate-limits login paths, briefly caches anonymous pages and proxies everything else to `web`. |
| `web` | gunicorn. Its image entrypoint runs `migrate`, `initdb`, `compile_themes` and `collectstatic` on every start, so the first start of a new version takes longer. |
| `celery_worker`, `celery_beat` | Background and periodic tasks: federation delivery, imports, image processing, feeds. |
| `db`, `redis_activity`, `redis_broker` | Local PostgreSQL 17 and two Redis instances (`local` profile). |
| `db_backup` | Upstream backup image (`local` profile): daily `pg_dump` at 00:00 UTC into `./data/backups`, pruned at 05:00 to 14 daily, 4 weekly and then monthly dumps. Dumps use the custom format: restore them with `pg_restore`, not `psql`. |

The static files are not part of this repository. `web` writes them into `./data/static` on start (`collectstatic`), and nginx reads the same directory read-only. Uploaded media lands in `./data/images`, which `web`, the Celery services and nginx all mount. Upstream's Flower (Celery monitor) is left out of this stack for now.

## Setup

1. Copy `.env.dist` to `.env`.
2. Set `DOMAIN` and `TRAEFIK_HOST` to the public hostname. `DOMAIN` is baked into every federated object, so pick it once.
3. Generate `SECRET_KEY`, `POSTGRES_PASSWORD`, `REDIS_ACTIVITY_PASSWORD` and `REDIS_BROKER_PASSWORD`, for example with `openssl rand -hex 32` each.
4. Fill in the `EMAIL_*` settings. Sign-up confirmation and password resets need working SMTP.
5. Start the stack and print the admin code:

   ```shell
   docker compose up -d
   docker compose exec web python manage.py admin_code
   ```

6. Open the site, which redirects to `/setup`, and register the first admin with that code.

## Networking

The stack defaults to the Traefik variant ([_docs/traefik.md](../_docs/traefik.md)). Only `nginx` joins the `traefik` network and gets a router. Nothing publishes a port. With `COMPOSE_VARIANT=default` or `databases`, nginx is published on `127.0.0.1:8430` instead, for your own reverse proxy.

Whatever proxy is in front must terminate TLS, keep the `Host` header and set `X-Forwarded-For`. nginx always tells BookWyrm the request was HTTPS, because BookWyrm builds `https://` URLs and secure cookies for any `DOMAIN` other than `localhost`. nginx takes the client address from `X-Forwarded-For` when the request comes from a private network address (Docker networks, a local proxy). The login rate limit and logs then see real clients.

gunicorn listens on `[::]:8000` in the upstream image. That works on Docker's usual IPv4-only networks (the socket is dual-stack), but fails on hosts that boot with IPv6 disabled in the kernel.

### Public access and federation

Other servers must reach the instance for federation to work, so a private `default-access@file` allow list breaks it. For a public instance, use a public access policy and, optionally, the shared Anubis bot firewall:

```dotenv
TRAEFIK_ACCESS_POLICY=public-access@file,anubis@file
```

Upstream bundles its own Anubis with rules that let federation through. With the shared Anubis, enable the equivalent BookWyrm rules: uncomment the `bookwyrm-*` example in your live `anubis/config/policy.yml` (copied from [`policy.yml.dist`](../anubis/config/policy.yml.dist)) and set your hostname. Without them, remote servers get challenged and federation silently stops.

Uploads go up to `DATA_UPLOAD_MAX_MEMORY_MiB` (100 MiB by default) in both Django and nginx. Traefik does not limit request bodies unless you add an `upload-*@file` middleware. If you add one, keep its limit at least as large.

## Shared database services

To use PostgreSQL and Redis from the shared `databases` network ([_docs/databases_network.md](../_docs/databases_network.md)) instead of the bundled ones:

```dotenv
COMPOSE_VARIANT=traefik_databases
COMPOSE_PROFILES=
POSTGRES_HOST=postgres
REDIS_ACTIVITY_HOST=redis
REDIS_ACTIVITY_DB_INDEX=0
REDIS_BROKER_HOST=redis
REDIS_BROKER_DB_INDEX=1
```

`POSTGRES_HOST` is the database container's name on that network, or the network gateway IP for PostgreSQL running on the host. With an empty `COMPOSE_PROFILES`, the local `db`, Redis and `db_backup` services are not started, so back up the shared database yourself. One Redis server can host both logical instances on different DB indexes. Set the `REDIS_*_PASSWORD` values to whatever that server expects, or leave them empty if it has no password.

## Upgrading

Upstream publishes only exact `vX.Y.Z` image tags, and `latest` lags behind when a version is tagged without a GitHub release. Pin `IMAGE_TAG` and `DB_BACKUP_IMAGE_TAG` and upgrade deliberately:

1. Read the release notes for every version you skip.
2. Take a database backup.
3. Set the new tags in `.env`, then `docker compose pull && docker compose up -d`.

`web` applies migrations on start, and the Celery services wait until it is healthy. Some releases ask for extra management commands, which run as `docker compose exec web python manage.py <command>`.

## Moving from an upstream source checkout

An instance deployed with upstream's own Compose file keeps its data in named volumes such as `<project>_pgdata` and `<project>_media_volume`. The container paths are the same here, so the data moves over as-is:

| Upstream volume | Here |
|---|---|
| `pgdata` | `./data/postgres` |
| `media_volume` | `./data/images` |
| `exports_volume` | `./data/exports` |
| `redis_activity_data` | `./data/redis_activity` |
| `redis_broker_data` | `./data/redis_broker` |
| `backups` | `./data/backups` |
| `static_volume` | not needed: regenerated on start |

1. Back up the database with `pg_dump`, and keep a copy of the media.
2. Stop the old stack.
3. Copy each volume's contents into the matching directory. Keep ownership as it is: use `cp -a` as root.
4. Carry over the old `.env` values. Most names match. `DOMAIN`, `SECRET_KEY` and all passwords must stay the same.
5. Start this stack with the target `IMAGE_TAG`. Prebuilt images exist from v0.8.6 on, and BookWyrm's migrations bring an older v0.8.x database up to the target version in one run. Rehearse on a copy of the data first, then check the release notes of the skipped versions for manual steps. For example, v0.9.4 adds `repair_series` for series data.
