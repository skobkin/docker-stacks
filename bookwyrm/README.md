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
| `db` | Local PostgreSQL 17 (`local-db` profile). |
| `db_backup` | Upstream backup image (`local-db` profile): daily `pg_dump` at 00:00 UTC into `./data/backups`, pruned at 05:00 to 14 daily, 4 weekly and then monthly dumps. Dumps use the custom format: restore them with `pg_restore`, not `psql`. |
| `redis_activity`, `redis_broker` | Two local Redis instances (`local-redis` profile). `redis_activity` holds the activity feeds, Django's cache and the login sessions. `redis_broker` holds the Celery queue. |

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

The stack defaults to the Traefik variant ([_docs/traefik.md](../_docs/traefik.md)). Only `nginx` joins the `traefik` network and gets a router. Nothing publishes a port. With `COMPOSE_VARIANT=default` or `databases`, nginx is published on `127.0.0.1:8430` instead, for your own reverse proxy. The variants are described in `.env.dist` and [`compose.features.yml`](compose.features.yml).

The stack's nginx is not an edge proxy: it does no TLS and needs Traefik or another proxy in front. It is there because the image has no web server for the files `collectstatic` produces and for uploaded media, and it carries upstream's login rate limit and anonymous page cache.

Whatever proxy is in front must terminate TLS, keep the `Host` header and set `X-Forwarded-For`. nginx always tells BookWyrm the request was HTTPS, because BookWyrm builds `https://` URLs and secure cookies for any `DOMAIN` other than `localhost`. nginx takes the client address from `X-Forwarded-For` when the request comes from a private network address (Docker networks, a local proxy). The login rate limit and logs then see real clients.

gunicorn listens on `[::]:8000` in the upstream image. That works on Docker's usual IPv4-only networks (the socket is dual-stack), but fails on hosts that boot with IPv6 disabled in the kernel.

### Public access and federation

Other servers must reach the instance for federation to work, so a private `default-access@file` allow list breaks it. For a public instance, use a public access policy and, optionally, the shared Anubis bot firewall:

```dotenv
TRAEFIK_ACCESS_POLICY=public-access@file,anubis@file
```

Upstream bundles its own Anubis with rules that let federation through. With the shared Anubis, enable the equivalent BookWyrm rules: uncomment the `bookwyrm-*` example in your live `anubis/config/policy.yml` (copied from [`policy.yml.dist`](../anubis/config/policy.yml.dist)) where it stands, below the deny imports. Replace only the hostname inside the host pattern of both rules. Then run `docker compose up -d --force-recreate` in the `anubis` stack, because a plain `up -d` keeps the old policy. Without these rules, remote servers get challenged and federation silently stops.

Uploads go up to `DATA_UPLOAD_MAX_MEMORY_MiB` (100 MiB by default) in both Django and nginx. The router also applies `upload-250m@file` from the Traefik stack's `shared.yml`, so that file must be in place. To use another limit, name a different middleware in `TRAEFIK_UPLOAD_MIDDLEWARE` (for example `upload-10g@file` if you raise the upload limit past 250 MiB). Set it empty to drop the middleware and leave the limit to nginx and Django. Whichever you choose, keep Traefik's limit at least as large as `DATA_UPLOAD_MAX_MEMORY_MiB`.

## Database setups

BookWyrm needs one PostgreSQL database and two Redis instances (activity feeds with cache and login sessions, and the Celery broker). Each can be bundled with the stack or taken from a shared server on the `databases` network ([_docs/databases_network.md](../_docs/databases_network.md)). Two settings select the setup:

- `COMPOSE_PROFILES` starts the bundled services: `local-db` runs `db` and `db_backup`, and `local-redis` runs `redis_activity` and `redis_broker`.
- `COMPOSE_VARIANT` must be a `*databases` variant (`traefik_databases`, or `databases` without Traefik) as soon as anything comes from the shared network, so that `web` and the Celery services join it.

| Setup | `COMPOSE_PROFILES` | `COMPOSE_VARIANT` |
|---|---|---|
| [Everything bundled](#everything-bundled) (default) | `local-db,local-redis` | any |
| [Shared PostgreSQL, bundled Redis](#shared-postgresql-bundled-redis) | `local-redis` | `traefik_databases` or `databases` |
| [Shared PostgreSQL and Redis](#shared-postgresql-and-redis) | empty | `traefik_databases` or `databases` |

### Everything bundled

What `.env.dist` ships, and the closest match to upstream's own Compose setup. Nothing to change: generate the `POSTGRES_PASSWORD` and `REDIS_*_PASSWORD` values as in [Setup](#setup).

```dotenv
COMPOSE_VARIANT=traefik
COMPOSE_PROFILES=local-db,local-redis
POSTGRES_HOST=db
REDIS_ACTIVITY_HOST=redis_activity
REDIS_BROKER_HOST=redis_broker
```

### Shared PostgreSQL, bundled Redis

```dotenv
COMPOSE_VARIANT=traefik_databases
COMPOSE_PROFILES=local-redis
POSTGRES_HOST=postgres
```

`POSTGRES_HOST` is the database container's name on the `databases` network, or the network gateway IP for PostgreSQL running on the host. Set `PGPORT` if it isn't 5432. Create the role and database there first, with the `POSTGRES_USER`, `POSTGRES_PASSWORD` and `POSTGRES_DB` from `.env`. Without `local-db` there is no `db_backup` either, so back up the shared database yourself. The Redis settings stay as shipped.

### Shared PostgreSQL and Redis

PostgreSQL as above, plus the repository's `redis` stack, which has no password:

```dotenv
COMPOSE_VARIANT=traefik_databases
COMPOSE_PROFILES=
POSTGRES_HOST=postgres
REDIS_ACTIVITY_HOST=redis
REDIS_ACTIVITY_DB_INDEX=2
REDIS_ACTIVITY_PASSWORD=
REDIS_BROKER_HOST=redis
REDIS_BROKER_DB_INDEX=3
REDIS_BROKER_PASSWORD=
```

> **Pick free Redis databases.** BookWyrm's two instances must not share a DB index with each other or with another stack: the broker queue and the feed keys would mix with other apps' data. The indexes above are only examples. See which ones already hold keys:
>
> ```shell
> docker exec redis redis-cli INFO keyspace
> ```
>
> Each `dbN:keys=…` line is a database in use. A database stays out of this list while it is empty, so also check the other stacks' `.env` files for the indexes they are configured with.

The remaining combination, bundled PostgreSQL with shared Redis (`COMPOSE_PROFILES=local-db`), works the same way.

## S3-compatible storage

With `USE_S3=true` and the `AWS_*` settings from upstream's `.env.example`, BookWyrm keeps uploaded media and static files in the bucket and links to them under `AWS_S3_CUSTOM_DOMAIN`. `./data/images` and `./data/static` then stay empty, and nginx's `/images/` and `/static/` locations go unused. Every `web` start still runs `collectstatic` and `compile_themes`, which now upload to the bucket. Exports stay in `./data/exports` unless `USE_S3_FOR_EXPORTS=true`, which needs a separate, private bucket (`EXPORTS_*` settings).

## Updating to a new release

Upstream's [update guide](https://docs.joinbookwyrm.com/updating.html) pulls the `production` branch and rebuilds the image with `./bw-dev update`. Here the image is prebuilt, and the `web` entrypoint already runs `migrate`, `compile_themes` and `collectstatic`. For each release:

1. **Pick the target tag** from the [releases](https://codeberg.org/bookwyrm-social/bookwyrm/releases). Releases up to v0.10.2 are also on [GitHub](https://github.com/bookwyrm-social/bookwyrm/releases), and some versions are tags without release notes. Image tags are exact (`vX.Y.Z`). Don't rely on `latest`.
2. **Read the notes of every release** between your version and the target. Look for breaking changes and for management commands to run after upgrading.
3. **Check what upstream changed in its deployment files.** Compare the tags (`https://codeberg.org/bookwyrm-social/bookwyrm/compare/vOLD...vNEW`) for `docker-compose.yml`, `nginx/` and `.env.example`. This stack copies the Celery commands and queue list, the nginx locations and the settings from them. If any of those changed, update the stack first.
4. **Back up the database:**

   ```shell
   docker compose exec db_backup bookwyrm-backup.sh
   ```

   The dump lands in `./data/backups`, named after today's date, so it replaces today's earlier dump. With a shared database, use your own backup instead.
5. **Set `IMAGE_TAG` and `DB_BACKUP_IMAGE_TAG`** in `.env` to the new version.
6. **Pull and restart:**

   ```shell
   docker compose pull
   docker compose up -d
   ```

   `web` runs migrations before gunicorn starts. Until it is healthy again, nginx returns 502 and the Celery services wait.
7. **Watch the start-up** with `docker compose logs -f web`, until `Static assets collected` is followed by gunicorn listening. Then check that `docker compose ps` shows everything healthy.
8. **Run any commands** the release notes ask for:

   ```shell
   docker compose exec web python manage.py <command>
   ```

If home feeds look wrong after an update, rebuild them from the database:

```shell
docker compose exec web python manage.py populate_streams
```

If something has gone badly wrong, clear them first with `erase_streams`.

## Migrating from the upstream installation

This guide is for an instance installed as in upstream's [production guide](https://docs.joinbookwyrm.com/install-prod.html): a checkout of the `production` branch, images built with `docker compose up --build`, and upstream's nginx with certbot on ports 80/443. That setup keeps its data in named volumes, which Compose prefixes with the project name (the checkout's directory name by default, so `bookwyrm_pgdata` and so on). The container paths are the same here, so the data copies over as it is:

| Upstream volume | This stack | |
|---|---|---|
| `bookwyrm_pgdata` | `./data/postgres` | required. Skip with shared PostgreSQL: restore the dump instead (step 5) |
| `bookwyrm_media_volume` | `./data/images` | required: covers, avatars, uploads. Skip with `USE_S3=true`: the media is in the bucket |
| `bookwyrm_exports_volume` | `./data/exports` | user exports. Skip with `USE_S3_FOR_EXPORTS=true` |
| `bookwyrm_redis_activity_data` | `./data/redis_activity` | feeds, cache and login sessions. Without it every user is logged out; feeds can be rebuilt with `populate_streams`. Skip with shared Redis |
| `bookwyrm_redis_broker_data` | `./data/redis_broker` | queued Celery tasks. Skip with shared Redis |
| `bookwyrm_backups` (v0.9.0+) | `./data/backups` | optional |
| `bookwyrm_static_volume` | — | not needed: regenerated on start |

The `certbot/` directory isn't needed either, because Traefik issues its own certificate.

1. **Check the running version and the volume names** in the old checkout:

   ```shell
   git describe --tags
   docker volume ls --filter name=bookwyrm_
   docker compose exec db postgres --version
   ```

   The data directory only copies over to the same PostgreSQL major version. Upstream has used 17 since at least v0.8.5, which matches `DB_IMAGE_TAG`. If your setup runs an older major, set `DB_IMAGE_TAG` to it. A newer one (18 or later) does not fit the bundled `db`: the `postgres:18` images expect their volume at another path, and the PostgreSQL 17 `pg_dump` in `db_backup` cannot dump a newer server. Use a shared PostgreSQL and restore the dump instead. Prebuilt BookWyrm images exist from v0.8.6 on. An older v0.8.x database is brought up to the target version by the migrations on first start. Still, read the release notes of the skipped versions (see [Updating to a new release](#updating-to-a-new-release)).
2. **Stop writes and take a database dump** in the old checkout. Stop nginx so no new requests arrive, and give the Celery worker a few minutes to work through the queued tasks (`docker compose logs -f celery_worker` goes quiet). Then stop everything, start only the database and dump it. Use your own `POSTGRES_USER` and `POSTGRES_DB` if you changed them:

   ```shell
   docker compose stop nginx
   # wait for the worker to finish the queue
   docker compose stop
   docker compose start db
   docker compose exec -T db pg_dump -U bookwyrm -Fc bookwyrm > bookwyrm-before-migration.dump
   ```

   Nothing writes to the database from here on, so the dump and the copied volumes hold the same state. The dump is the source for a shared PostgreSQL and a backup otherwise.
3. **Stop the old stack** in the old checkout with `docker compose down`. Do not add `-v`: the volumes are only copied, so the old setup stays intact for a rollback.
4. **Prepare this stack**: copy `.env.dist` to `.env` and carry over the old `.env` values:
   - These must stay identical: `DOMAIN` and `SECRET_KEY`. So must `POSTGRES_USER`, `POSTGRES_DB` and `POSTGRES_PASSWORD` when you copy the data directory, because PostgreSQL keeps the role inside it.
   - The Redis passwords may stay or be regenerated: the bundled Redis takes them from the command line and does not store them with the data.
   - If the old setup already used a shared Redis or PostgreSQL, keep its host, port, DB indexes and passwords, and skip copying that data.
   - Moving to the shared Redis instead of the bundled one: set the `REDIS_*` values as in [Shared PostgreSQL and Redis](#shared-postgresql-and-redis). Use that server's password (none for the repository's `redis` stack) and free DB indexes. The old feeds and login sessions stay behind: every user has to log in again, and the feeds are rebuilt after the first start (step 7).
   - Copy over the `EMAIL_*` settings, any S3 settings (`USE_S3`, `AWS_*`, `USE_S3_FOR_EXPORTS`, `EXPORTS_*`), and any tuning you changed (`ENABLE_*`, `PREVIEW_*`, `DATA_UPLOAD_MAX_MEMORY_MiB`, …). With S3 the bucket keeps serving the media, so nothing changes there.
   - The host names (`POSTGRES_HOST=db`, `REDIS_ACTIVITY_HOST=redis_activity`, `REDIS_BROKER_HOST=redis_broker`) match upstream's defaults. The bundled Redis services always listen on 6379.
   - These aren't used here: `EMAIL` (certbot), `NGINX_SETUP`, `PORT` and `FLOWER_*`.
   - Set `TRAEFIK_HOST` to the same value as `DOMAIN`, and pick an access policy (see [Public access and federation](#public-access-and-federation)).
5. **Copy the volumes** into `./data`. Run this from this stack's directory, and change the `bookwyrm_` prefix if your project name differs. Remove the pairs the table above says to skip: `media_volume:images` with S3, `exports_volume:exports` with S3 exports, and both `redis_*` pairs with shared Redis:

   ```shell
   for pair in pgdata:postgres media_volume:images exports_volume:exports \
               redis_activity_data:redis_activity redis_broker_data:redis_broker; do
     docker run --rm -v "bookwyrm_${pair%%:*}:/from:ro" -v "$PWD/data/${pair##*:}:/to" \
       alpine cp -a /from/. /to/
   done
   ```

   Moving to a shared PostgreSQL instead: leave out `pgdata:postgres`, create the role and an empty database on the shared server, and restore the dump from step 2 into it. Export `PGPASSWORD` first, and use your `POSTGRES_HOST`, `POSTGRES_USER` and `POSTGRES_DB`. The `postgres` image tag must be at least the old server's major version, or `pg_restore` cannot read the dump:

   ```shell
   docker run --rm -i --network databases -e PGPASSWORD postgres:17 \
     pg_restore -h postgres -U bookwyrm -d bookwyrm --no-owner < bookwyrm-before-migration.dump
   ```

6. **Point the hostname at Traefik.** The old nginx no longer holds ports 80/443, so the Traefik stack can take them on the same host. Otherwise update DNS.
7. **Start the new stack**: set `IMAGE_TAG` to the target release, then run `docker compose up -d` and `docker compose logs -f web`. On a larger database, the first start runs all migrations since the old version and takes a while. With shared Redis, fill the empty feeds once `web` is healthy: `docker compose exec web python manage.py populate_streams`.
8. **Check the result**:
   - Log in.
   - Open a book page and some covers.
   - From another fediverse account, look up a local user to confirm federation works through Traefik and Anubis.
   - Run the release-specific commands from the skipped versions' notes. For example, v0.9.4 added `repair_series` for series data, which you can check first with `--dry-run`.

**Rollback**: run `docker compose down` here, then `docker compose up -d` in the old checkout. The old volumes were not touched, so anything written after the switch is lost.

**Cleanup**: once the new stack has run fine for a while, remove the old volumes by name. Do not run `docker compose down -v` in the old checkout. Both directories are usually named `bookwyrm`, so Compose treats them as one project, and that command would also stop and remove the new stack's containers. Change the prefix as in step 5, and leave out the volumes that step 1 did not list:

```shell
docker volume rm bookwyrm_pgdata bookwyrm_media_volume bookwyrm_exports_volume \
  bookwyrm_redis_activity_data bookwyrm_redis_broker_data bookwyrm_backups bookwyrm_static_volume
```

Then delete the old checkout.
