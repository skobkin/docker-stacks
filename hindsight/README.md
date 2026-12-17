# Hindsight

[Hindsight](https://github.com/hindsightai/hindsight) provides long-term
memory for AI agents. This stack runs the API, MCP server, Control Plane UI,
and embedded PostgreSQL (pg0) in one container.

## Setup

The external `ai-tools` network is mandatory. Hindsight uses it to reach a
same-network `llama-swap` instance and to accept connections from services such
as Hermes without publishing the API beyond the Docker host.

```shell
docker network create ai-tools
cp .env.dist .env
nano -w .env
mkdir -p data models
sudo chown -R 1000:1000 data models
docker compose up -d
```

Generate different values for `HINDSIGHT_API_KEY` and
`HINDSIGHT_CP_ACCESS_KEY` before starting the stack:

```shell
openssl rand -hex 32
```

The upstream image runs as UID/GID 1000. The bind-mounted `data` and `models`
directories must be writable by that user or Hindsight will not start.

## Image and upgrades

The default image is `ghcr.io/vectorize-io/hindsight:1`. Override it with
`IMAGE_REPO` and `IMAGE_TAG`; upstream also serves the same images as
`images.hindsight.ai/hindsight`.

The `1` tag follows every 1.x release, and upstream has shipped breaking changes
in 1.x minor releases. Database migrations run automatically at startup and are
not reverted by going back to an older image, so [back up](#backup-and-restore)
before updates, or pin a minor tag such as `1.3`. Read
[UPGRADE.md](../UPGRADE.md) before moving an existing 0.9 instance to 1.x.

## Endpoints

The default local endpoints are:

| Purpose | URL |
|---|---|
| REST API and documentation | `http://127.0.0.1:8419` |
| MCP, per bank | `http://127.0.0.1:8419/mcp/<bank_id>/` |
| Control Plane UI | `http://127.0.0.1:8418` |
| Same-network API | `http://hindsight:8888` |

REST and MCP clients authenticate with `HINDSIGHT_API_KEY` as a Bearer token.
The browser UI additionally prompts for `HINDSIGHT_CP_ACCESS_KEY`.

## Model provider

The tracked template defaults to the OpenAI-compatible endpoint exposed by the
repository's `llama-swap` stack on `ai-tools`:

```text
http://llama-swap:8080/v1
model: gemma-4-e4b-noreason
```

The model alias must exist in the deployed `llama-swap` configuration. Strict
schema output is enabled because it improves structured extraction with small
self-hosted models. LLM requests, including reflect, time out after
`HINDSIGHT_API_LLM_TIMEOUT` seconds (120 here).

For a cheap hosted alternative, comment the active llama-swap variables in
`.env` and uncomment the native MiniMax example using `MiniMax-M3`. Do not set a
base URL for the native MiniMax provider; it uses the global API endpoint.
See the [supported models and providers](https://hindsight.ai/oss/developer/models).

### Embedding and reranking models

By default both run on the CPU inside the container; the official image has no
GPU support for them. The Compose file pins them so that an image update cannot
change them; `.env` can override either one.

| Purpose | Model |
|---|---|
| Embeddings | `BAAI/bge-small-en-v1.5` |
| Reranking | `cross-encoder/ms-marco-MiniLM-L-6-v2` |

The Hugging Face cache is kept under `HOST_MODELS_DIR` (default `./models`). The
first start downloads the local models in use (about 220 MB for both) and needs
access to `huggingface.co`; the API does not start if a download fails. Later
starts and container recreations use the cache.

The mount hides the models bundled in the image, so any other local model is
also downloaded into this directory once, including the one knowledge banks use
when enabled. The directory can be deleted and is rebuilt on the next start.

An external embedding or reranking server can replace either model, selected by
`HINDSIGHT_API_EMBEDDINGS_PROVIDER` or `HINDSIGHT_API_RERANKER_PROVIDER`. For a
slow or CPU-only embedding server, see the commented settings in `.env.dist`.

## Optional features

[Knowledge banks](https://hindsight.ai/oss/developer/knowledge-banks) are
disabled; set `HINDSIGHT_API_ENABLE_KB=true` to enable them.
[Decision models](https://hindsight.ai/oss/developer/decision-models) are not
configured; `.env.dist` has commented examples.

## Traefik

Set `COMPOSE_VARIANT=traefik`, configure `TRAEFIK_HOST`, and create the
external `traefik` network to expose Hindsight on the LAN. See the common
[Traefik usage guide](../_docs/traefik.md) and
[network setup](../_docs/traefik_network.md).

A single hostname serves both components without a custom image build:

- `/v1`, `/mcp`, `/docs`, `/openapi.json`, `/health` (including sub-paths such
  as `/health/live`), `/version`, and `/metrics` route to the API on port 8888.
- All remaining paths, including `/`, route to the Control Plane on port 9999.

The API router has a higher priority than the UI catch-all. Both use the shared
`websecure` entrypoint and `default-access@file` policy by default; no
router-level TLS settings override the entrypoint configuration.

With `TRAEFIK_HOST=hindsight.example.com`, use:

```text
API: https://hindsight.example.com
MCP: https://hindsight.example.com/mcp/<bank_id>/
UI:  https://hindsight.example.com/
```

The access-policy middleware is an additional layer in front of Hindsight's
own Bearer-token authentication. It must allow the authentication method used
by non-browser API and MCP clients.

## Hermes

Hermes has a native Hindsight provider; do not install the deprecated
standalone plugin. Run the setup wizard and select `hindsight`:

```shell
hermes memory setup
hermes memory status
```

For Hermes running on the same VPS Docker network, configure
`HINDSIGHT_API_URL=http://hindsight:8888` and set `HINDSIGHT_API_KEY` to this
stack's API key. The resulting `~/.hermes/hindsight/config.json` should retain
these integration settings:

```json
{
  "mode": "cloud",
  "api_url": "http://hindsight:8888",
  "api_key": "replace-with-hindsight-api-key",
  "bank_id": "hermes",
  "memory_mode": "hybrid",
  "autoRecall": true,
  "autoRetain": true,
  "recallBudget": "mid"
}
```

Here `cloud` means connecting to a remote Hindsight API; the URL can point to
this self-hosted container. See the
[Hindsight Hermes integration](https://hindsight.ai/oss/sdks/integrations/hermes).

## Claude Code, Codex, and OpenCode

Use Hindsight's unified coding-agents package instead of the superseded
per-agent plugins. Install all three against the LAN endpoint:

```shell
npx @vectorize-io/hindsight-coding-agents install \
  claude-code codex opencode \
  --server self-hosted \
  --api-url https://hindsight.example.com \
  --api-token replace-with-hindsight-api-key
```

The installer stores the shared configuration in
`~/.hindsight/coding-agent.json`. Its default bank template is
`coding-agent::{gitProject}`, so Claude Code, Codex, and OpenCode share one
memory bank per repository, including linked worktrees. The integration seeds
Git history and a codebase survey, recalls knowledge at session start, and
retains sessions automatically; its pipeline replaces the Hermes-specific
`memory_mode`, `autoRecall`, `autoRetain`, and `recallBudget` controls.

Integration details:

- [Hindsight coding agents](https://hindsight.ai/oss/sdks/integrations/coding-agents)
- [Claude Code MCP](https://code.claude.com/docs/en/mcp)
- [Codex MCP](https://developers.openai.com/codex/mcp)
- [OpenCode plugins](https://opencode.ai/docs/plugins/)
- [MCP client configuration](../_docs/mcp.md) — manual setup of any MCP server, including this one, in Claude Code, Codex, OpenCode, and Hermes

## Storage and resources

Embedded pg0 data is persisted under `HOST_DATA_DIR` (default `./data`). Allow
the 75-second Compose stop grace period so in-flight work finishes and
PostgreSQL can flush its WAL cleanly.

`SHM_SIZE` defaults to `1g`, a practical default for the embedded PostgreSQL
deployment. The full Hindsight image also loads local embedding and reranking
models; budget roughly 2 GiB for the API plus 1 GiB or more for the database.
Upstream recommends an external PostgreSQL service for larger or
production-critical deployments.

## Backup and restore

Archive the data directory and `.env` while the stack is stopped. Adjust `data`
if `HOST_DATA_DIR` points elsewhere:

```shell
docker compose stop
sudo tar --numeric-owner -cpzf ~/hindsight-backup-$(date +%F).tar.gz data .env
docker compose start
```

The archive contains memories and secrets; store it accordingly.

To restore, set `IMAGE_TAG` to the version that wrote the backup (`GET /version`
reports it while the stack runs, so note it down), set the current data aside,
and unpack the archive:

```shell
docker compose down
sudo mv data data.old
sudo tar --numeric-owner -xpzf ~/hindsight-backup-YYYY-MM-DD.tar.gz data
docker compose up -d
```

## References

- [Hindsight documentation](https://hindsight.ai/oss)
- [Docker installation](https://hindsight.ai/oss/developer/installation)
- [Configuration reference](https://hindsight.ai/oss/developer/configuration)
- [MCP server](https://hindsight.ai/oss/developer/mcp-server)
