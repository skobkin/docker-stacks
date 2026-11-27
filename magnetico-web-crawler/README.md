# magnetico-web-crawler

DHT crawler of [magnetico-web](../magnetico-web/) (`magnetico crawl`, magnetico-web 0.8.0+). It discovers torrents on the BitTorrent DHT, keeps them in a durable local SQLite queue and delivers them over authenticated HTTPS to the `magnetico-ingest` service of a magnetico-web stack. It has no database access, so it can run on the same host as magnetico-web or on any other machine with a good DHT-reachable connection.

This stack replaces the former `magneticod` stack (boramalper crawler writing directly to the database).

- [Crawler guide](https://git.skobk.in/skobkin/magnetico-web/src/branch/master/docs/crawler.md)
- [Git](https://git.skobk.in/skobkin/magnetico-web)

## Setup

```shell
# 1. On the magnetico-web host: register this crawler. The token is printed ONCE.
docker compose run --rm magnetico-cli ingest crawler add my-crawler

# 2. On the crawler host: environment file. Set MAGNETICO_CRAWL_INGEST_URL to the magnetico-web
#    public URL (https://<TRAEFIK_HOST>) and MAGNETICO_CRAWL_INGEST_TOKEN to the token from step 1.
cp .env.dist .env
chmod 600 .env
nano -w .env

# 3. Queue directory: must be writable by the container user (10001, or PUID/PGID).
sudo chown 10001:10001 data

# 4. Start.
docker compose up -d
```

The crawler always delivers to the configured `https://` URL, also when it runs on the same host as magnetico-web. Plain `http://` is accepted only for a loopback host, and redirects are not followed.

Check the path from the crawler host before starting (expected: `200` with `{"exists":[],"missing":[],"unknown":[]}`; `401` means a wrong token):

```shell
curl -sS -i -X POST https://magnet.example.com/api/ingest/v1/torrents/exists \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' -d '{"info_hashes":[]}'
```

If the magnetico-web Traefik access policy is a private allow-list, it must include this crawler's public IP.

## Network

- **Inbound UDP on `BIND_PORT`** (default `64879`, the value from the old `magneticod` `.env.dist`) is needed for DHT traffic. It is published by the stack; allow it on the host firewall and forward the same port on NAT.
- Outbound UDP to the DHT and the bootstrap nodes, outbound TCP to arbitrary peers, and outbound TCP 443 to the ingest host.
- There is no inbound TCP or HTTP port.

## Operation

- No health endpoint: watch the logs. A `crawl summary` line every 5 minutes should show `leech started` and `send acked` growing, `unauthorized=0` and a small `queue records=`.
- If ingest or the network is down, records stay in `data/` (up to `MAGNETICO_CRAWL_QUEUE_MAX_BYTES`) and are delivered later. Keep `data/` on a local filesystem that honours `fsync` (ext4/xfs, not NFS/SMB). One crawler per queue directory.
- Queue diagnostics, only while the crawler is stopped:

  ```shell
  docker compose stop
  docker compose run --rm --no-deps magnetico-web-crawler crawl check-queue --queue-dir /data
  docker compose start
  ```

- Token rotation: `ingest crawler rotate-token <name>` on the magnetico-web host, update `.env` here, then `docker compose up -d`.
- Troubleshooting table: [crawler.md §9](https://git.skobk.in/skobkin/magnetico-web/src/branch/master/docs/crawler.md#9-troubleshooting).
