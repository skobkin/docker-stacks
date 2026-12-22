# Radiance

[Radiance](https://codeberg.org/StillDeadcode/radiance) is an inference server for AMD GPUs
with its own engine (C++/HIP, not llama.cpp). One process serves a fleet of models behind a
single port and loads, parks or unloads them on demand. It speaks the OpenAI API
(`/v1/chat/completions`, `/v1/embeddings`, ...), the Anthropic API (`/v1/messages`) and
llama-server's native endpoints, and has a web dashboard at `/`.

Upstream: [docs](https://radiance.stilldeadco.de/docs/) ·
[model catalog](https://radiance.stilldeadco.de/models/) ·
[Docker guide](https://codeberg.org/StillDeadcode/radiance/src/branch/main/docs/DOCKER.md) ·
[multi-model fleet](https://codeberg.org/StillDeadcode/radiance/src/branch/main/docs/MULTIMODEL.md)

The project is young (first release October 2026, several releases a week) and its
config format and flags still change between versions, so the image tag is pinned to an
exact version and the config template was validated against that version.

## Prerequisites

- The external `ai-tools` Docker network, see the [ai-tools](../_docs/ai_tools_network.md)
  guide.
- An AMD GPU and an `amdgpu` kernel driver that supports ROCm 10.1. No ROCm install is
  needed on the host. Enable "Above 4G Decoding" and "Resizable BAR" in the firmware.
- Keep `./models` on a local filesystem with direct I/O (ext4, XFS, btrfs).
- The published image bundles kernels for RDNA4, RDNA3 and Strix Point / Strix Halo.
  For other cards build an image locally, see
  [GPU architectures](#gpu-architectures-and-local-builds).

Radiance does not use ROCm from the host and does not run on NVIDIA or Intel GPUs.

## Setup

1. Copy `.env.dist` to `.env` and set `API_KEY`, `RENDER_GID`, `VIDEO_GID` and
   `TRAEFIK_HOST` (or `COMPOSE_VARIANT=default` for a localhost port).
2. Copy `config/radiance.yaml.dist` to `config/radiance.yaml`.
3. Put models into `./models` (see [Models](#models-and-conversion)).
4. Start the stack with `docker compose up -d`.

`API_KEY` is required and the stack refuses to start without it. Every request needs
`Authorization: Bearer <key>` or `X-Api-Key: <key>`, except `/health`, `/ping` and the
dashboard page.

The default variant is Traefik: no port is published, and other containers reach the
server over `ai-tools` at `http://radiance:8000/v1`. With `COMPOSE_VARIANT=default` the
port is bound to `127.0.0.1:8423`. See the [root README](../README.md) for the general
setup.

## GPU architectures and local builds

The `stilldeadcode/radiance` image bundles kernels for `gfx1201`/`gfx12-generic` (RDNA4),
`gfx11-generic` (RDNA3) and `gfx1150`/`gfx1151` (Strix Point / Strix Halo). For RDNA2,
Vega 20, CDNA1 or `gfx1200` build the image from the upstream repository and override
`IMAGE_REPO`/`IMAGE_TAG` in `.env` (examples are in `.env.dist`):

```shell
git clone https://codeberg.org/StillDeadcode/radiance.git && cd radiance
docker/build.sh -t 'gfx10-3-generic'
```

The engine itself starts on any AMD GPU family; the targets only decide which
hand-tuned kernels are bundled.

## Models and conversion

A model is a `.rad` container, an unquantised Hugging Face checkpoint directory, or a
Hugging Face repo ID. **Radiance cannot load a `.gguf` file**, so the model files of
[llama-swap](../llama-swap/README.md) cannot be shared between the two stacks: they have to
be converted or downloaded again.

Prebuilt `.rad` containers are listed in the [model catalog](https://radiance.stilldeadco.de/models/).
Check that a build supports your GPU before downloading: some community builds (for example
the `keptn/*` KTQ ones) need an out-of-tree plugin that targets RDNA4 only. The template in
`config/radiance.yaml.dist` only uses upstream recipes and stock kernels, and none of it
has been run on an RX 7800 XT yet.

The `radiance-convert` service runs `rad-convert` from the same image. It mounts
`./models` (read-write, at `/models`) and `./sources` (at `/sources`) and does not start
with `docker compose up`.

### Download a checkpoint or a prebuilt container

The image ships a small downloader (`hfget.sh`, uses `HF_TOKEN` for gated repos). Always
give it a destination, the image has no writable home:

```shell
HFGET="--entrypoint /opt/radiance/libexec/radiance/hfget.sh"

# Smoke test: a small prebuilt container (3 GB), no conversion needed.
docker compose run --rm $HFGET radiance-convert \
  StillDeadcode/minicpm5-2b-iq8r /models/minicpm5-2b-iq8r
```

### Convert from a Hugging Face checkpoint

Each upstream recipe's header contains the exact command. The recipes are inside the image
at `/opt/radiance/share/radiance/recipes/`. Example for Gemma 4 12B (int8, with Google's
assistant head for speculative decoding):

```shell
docker compose run --rm $HFGET radiance-convert google/gemma-4-12B-it /sources/gemma-4-12B-it
docker compose run --rm $HFGET radiance-convert google/gemma-4-12B-it-assistant /sources/gemma-4-12B-it-assistant

docker compose run --rm radiance-convert /sources/gemma-4-12B-it \
  --draft-model /sources/gemma-4-12B-it-assistant \
  --recipe /opt/radiance/share/radiance/recipes/gemma4-12b-i8g.recipe \
  --set quantization_config.quant_method=compressed-tensors \
  -o /models/gemma4-12b-i8g.rad
```

LiquidAI d1-2B (decision model, bf16, no recipe):

```shell
docker compose run --rm $HFGET radiance-convert LiquidAI/d1-2B /sources/d1-2B
docker compose run --rm radiance-convert /sources/d1-2B \
  --set decision.type=d1 -o /models/d1-2b-bf16.rad
```

Useful options (`rad-convert --help` and upstream
[TOOLS.md](https://codeberg.org/StillDeadcode/radiance/src/branch/main/docs/TOOLS.md)):

- `--plan-only` prints the plan for every weight and stops without writing anything: a
  quick check that the recipe fits the checkpoint.
- `--gpus 0` lets the quantisers use the card, `--cpu` forces the host path.
- `--max-ctx N` / `--max-seqs N` set the bounds the kernel coverage check runs at. If a
  conversion is refused for a kernel that only wider batches use, lower them to match
  your `max-model-len` and `max-num-seqs`.

### Convert a GGUF

`rad-convert` also packs a `.gguf` (or a split one, given by its first part). Point
`HOST_SOURCES_DIR` at `../llama-swap/models` in `.env` to read the llama-swap GGUFs in place:

```shell
docker compose run --rm radiance-convert /sources/<model>.gguf -o /models/<model>.rad
```

### Inspect a container

```shell
docker compose run --rm --entrypoint rad-info radiance-convert /models/gemma4-12b-i8g.rad
```

## Configuration and reload

`config/radiance.yaml` is read at start and is **not** watched. After editing `models:`,
`defaults:` or the tunable `scheduler:` keys:

```shell
docker compose kill -s SIGHUP radiance
```

or `POST /admin/reload` with the key. `POST /admin/reload/check` validates a candidate file
without applying it. Changing `server.host`, `server.port`, `cards` or
`memory.host-floor-mib` needs `docker compose up -d --force-recreate`.

Validate a config without a GPU or model files:

```shell
docker compose run --rm --no-deps radiance --config /config/radiance.yaml --check
```

By default `preload: false` and `ttl: 15m` with `park: unload` are set, so nothing is
loaded until the first request names a model and idle models release the card again.

## Using it

- OpenAI-compatible clients (for example Open WebUI): base URL `http://radiance:8000/v1`
  over `ai-tools`, API key = `API_KEY`. The model id is the entry name in the config.
- Anthropic API: `POST /v1/messages`. llama-server style `/completion`, `/props` and
  Prometheus `/metrics` are available as well.
- Dashboard: `/` (the page loads without a key, the data behind it needs it).
- Fleet state: `GET /admin/fleet`. Load or unload a model by hand with
  `POST /admin/models/<id>/load`, `.../park` and `.../unload`.

## Testing next to llama-swap

Both stacks can run side by side, but they share the one GPU and its VRAM:

- Only one of them should hold a big model at a time. `ttl: 15m` with `park: unload`
  releases Radiance's models after 15 minutes idle; unload one by hand with
  `POST /admin/models/<id>/unload` before benchmarking the other, and use llama-swap's
  `globalTTL` the same way.
- Leave room for the other stack with `memory.gpu-headroom-mib`, or fix a budget with
  `memory.gpu-memory-mib` (see the comments in the config template).
- Add `http://radiance:8000/v1` with the Radiance key as a second OpenAI connection in
  Open WebUI to compare both on the same prompts.

## Security notes

- Docker's default seccomp profile blocks io_uring and the NUMA calls of the ROCm runtime,
  so upstream runs the container with `seccomp=unconfined` and so does this stack. Upstream
  also ships a confining profile, `seccomp-radiance.json`: download it from the
  [repository](https://codeberg.org/StillDeadcode/radiance/src/branch/main/deploy/compose/seccomp-radiance.json)
  and set `SECCOMP_PROFILE` to its absolute path.
- Do not enable the `DO_NOT_USE_...remote_dashboard_access_without_apikey` server option;
  it opens the dashboard routes without a key.
- The container runs as `PUID:PGID` with the `render` and `video` groups added, not as root.
