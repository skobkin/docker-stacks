# Forgejo

[Forgejo](https://forgejo.org) is a lightweight self‑hosted Git forge.

## Prerequisites

This stack requires the external Docker network `forge`. Create it first:

```shell
docker network create forge
```

See the detailed guide in `../_docs/forge_network.md`. For general setup, follow the root `README.md`.

## Rate limiting (optional)

The `traefik_ratelimit` and `traefik_databases_ratelimit` variants limit the web and API routes that are expensive to serve. See [Rate limiting expensive Forgejo routes](../anubis/README.md#rate-limiting-expensive-forgejo-routes).
