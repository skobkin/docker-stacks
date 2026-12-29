# Fleetwork

A self-hosted live dashboard for Claude Code and Codex sessions: plan, progress and state of the agents on all your machines.

One container serves the web UI, the `/mcp` endpoint for the plan tools and the `/hooks` endpoint on port 8080. It keeps its data in SQLite, has a single user and runs as UID/GID 10001.

- [Upstream repository and documentation](https://git.skobk.in/skobkin/fleetwork)
- [Variables](https://git.skobk.in/skobkin/fleetwork#variables)

## Setup

```shell
# 1. Environment file. Set TRAEFIK_HOST, FW_PUBLIC_URL and FW_TRUSTED_PROXIES
#    (see "Trusted proxies" below).
cp .env.dist .env
nano -w .env

# 2. Data directory, writable by the container user.
sudo install -d -o 10001 -g 10001 data

# 3. Password hash. Put the printed line into .env.
docker run --rm -it skobkin/fleetwork hash-password

# 4. Start.
docker compose up -d
```

The password needs at least 12 characters and is the only thing that protects the dashboard, so generate a random one (`openssl rand -base64 18`) and keep it in a password manager. `hash-password` prints a whole `FW_PASSWORD_HASH='...'` line: replace the empty line in `.env` with it and **keep the single quotes**, or Compose treats the `$` signs as variables and the server gets a broken hash.

Then open `FW_PUBLIC_URL`, sign in and add a machine on the Machines page. To connect the machine, follow [Installing on a machine](https://git.skobk.in/skobkin/fleetwork#installing-on-a-machine). The MCP server must be registered under the name `fleetwork`, because the hooks match the tool names, and it authenticates with `Authorization: Bearer <machine key>`.

## Traefik

Traefik is the default variant: no host port is published and the external [`traefik` network](../_docs/traefik_network.md) must exist. See [common Traefik usage](../_docs/traefik.md).

Give Fleetwork a host name of its own. Over HTTPS the server sends `Strict-Transport-Security`, after which browsers insist on `https` for every port of that host name for a year.

### Access policy

The router uses `default-access@file` unless `TRAEFIK_ACCESS_POLICY` says otherwise. It must admit the addresses your agents connect from; if it does not, use `public-access@file`, which exists only after you copy `traefik/config/dynamic/public-access.yml.dist` to `public-access.yml` (see [Access policy](../_docs/traefik.md#access-policy)).

Don't put Authelia or Anubis in front of this router: agents call `/mcp` and `/hooks` with a machine key and cannot complete a browser sign-in or challenge.

### Trusted proxies

The server limits failed logins per client address, which it reads from the `X-Forwarded-For` header of the addresses in `FW_TRUSTED_PROXIES`. Without it every visitor has Traefik's address, so failed logins by anyone block all browsers that haven't signed in before.

The simple option is the subnet of the `traefik` network:

```shell
docker network inspect traefik -f '{{range $i, $c := .IPAM.Config}}{{if $i}},{{end}}{{$c.Subnet}}{{end}}'
```

Any container on that network can then fake the header and get around the login limits, so this only fits a network shared with trusted stacks.

A wrong or empty value doesn't stop the server. After the first sign-in, `docker compose logs fleetwork` must not show `X-Forwarded-For from an untrusted peer is ignored`; this warning is logged once per start and names the address the server saw.

A missing warning only shows that Traefik is trusted, not that Traefik itself sees the visitors' addresses. Enter a wrong password once from another machine: the `failed login` line in the log must show that machine's address in `client=`. If it shows a Docker gateway or another proxy, all visitors coming that way still share one login limit. This happens when something in front of Traefik hides the address, such as the HTTPS pass-through in [NGINX.md](../traefik/NGINX.md), and has to be fixed there or in Traefik, not in `FW_TRUSTED_PROXIES`.

If you are locked out, `docker compose restart fleetwork` clears the login limits.

The stricter option is to trust Traefik's address alone:

1. Pick a free address near the top of the subnet's range, as Docker assigns addresses from the bottom. For `172.18.0.0/16` that could be `172.18.255.250`.
2. Create `traefik/docker-compose.override.yml`, a local file which is not tracked (if you already have one, add to it). It isn't ignored either, so add `traefik/docker-compose.override.yml` to `.git/info/exclude` to keep it from being committed or removed by `git clean`; without it Traefik gets a dynamic address again:

   ```yaml
   services:
     traefik:
       networks:
         traefik:
           ipv4_address: 172.18.255.250
   ```

3. Run `docker compose up -d` in the `traefik` stack to recreate Traefik, then set `FW_TRUSTED_PROXIES=172.18.255.250` here and run `docker compose up -d` again.

Docker 28 and older refuse the address with a "user configured subnets" error; there the network has to be created with an explicit `--subnet`, which means recreating it with the stacks on it stopped.

## Without Traefik

Set the following in `.env` and open `http://localhost:8424`:

```dotenv
COMPOSE_VARIANT=default
FW_PUBLIC_URL=http://localhost:8424
FW_TRUSTED_PROXIES=
```

Keep `TRAEFIK_HOST` set for this variant too, because Compose refuses to render the stack without it.

Plain `http` is accepted for loopback addresses only. Access from other machines needs an HTTPS reverse proxy with WebSocket forwarding.

With your own HTTPS proxy on the host in front of the port, set `FW_PUBLIC_URL` to its `https` address and `FW_TRUSTED_PROXIES` to the gateway of the stack's own network, which is the address the container sees:

```shell
docker network inspect fleetwork_default -f '{{(index .IPAM.Config 0).Gateway}}'
```

The network exists only after the first `docker compose up -d`, so start the stack once, set the gateway and run `docker compose up -d` again. `docker compose down` removes the network, and the next start may give it another subnet: check the gateway again after that.

The proxy must add the visitor's address to `X-Forwarded-For` or overwrite the header with it. nginx by default passes on whatever the visitor sent, which lets anyone fake an address and get around the login limits; there, set `proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;`.

## Machine keys

Each machine has its own key, created on the Machines page and shown once. If the web UI is not an option, list and revoke keys from the command line:

```shell
docker compose exec fleetwork fleetwork keys list
docker compose exec fleetwork fleetwork keys revoke <machine name or id>
```

## Backup

Stop the container and copy the whole data directory, which belongs to UID 10001:

```shell
docker compose stop
sudo cp -a data /path/to/backup/
docker compose start
```

## Upgrading

Back up first, then:

```shell
docker compose pull
docker compose up -d
```

The default tag is `latest`. To control upgrades, set `IMAGE_TAG` to an exact release without the leading `v` (release `v0.1.0` is the tag `0.1.0`). There are no rolling major-version tags.

Database migrations run at startup and an older version refuses a newer database, so going back to an older tag also needs the backup restored. With `latest`, watchtower updates the image without a fresh backup, so keep scheduled backups or pin a tag.

After updating the server, [update the client and plugin](https://git.skobk.in/skobkin/fleetwork#updating) on each machine.
