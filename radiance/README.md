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

`API_KEY` is required: replace the placeholder, because the stack only refuses to start when the value is empty. Every request needs
`Authorization: Bearer <key>` or `X-Api-Key: <key>`, except `/health`, `/ping` and the
dashboard page.

The default variant is Traefik: no port is published, and other containers reach the
server over `ai-tools` at `http://radiance:8000/v1`. With `COMPOSE_VARIANT=default` the
port is bound to `127.0.0.1:8423`. See the [root README](../README.md) for the general
setup.

## GPU architectures and local builds

The `stilldeadcode/radiance` image bundles kernels for `gfx1201`/`gfx12-generic` (RDNA4),
`gfx11-generic` (all of RDNA3, including `gfx1101`) and `gfx1150`/`gfx1151`/`gfx1152`
(Strix Point / Strix Halo / Krackan). For RDNA2,
Vega 20, CDNA1 or `gfx1200` build the image from the upstream repository and override
`IMAGE_REPO`/`IMAGE_TAG` in `.env` (examples are in `.env.dist`):

```shell
git clone -b v2.12.0 https://codeberg.org/StillDeadcode/radiance.git && cd radiance
docker/build.sh -t 'gfx10-3-generic'
```

The script tags the image with the version of the source it builds, so check out the release
that `IMAGE_TAG` names.

The engine itself starts on any AMD GPU family; the targets only decide which
hand-tuned kernels are bundled.

## Models and conversion

A model is a `.rad` container, an unquantised Hugging Face checkpoint directory, or a
Hugging Face repo ID. **Radiance cannot load a `.gguf` file**, so the model files of
[llama-swap](../llama-swap/README.md) cannot be shared between the two stacks: download the
models again in a format from this page. Most quantised GGUFs cannot be converted either, see
[Convert a GGUF](#convert-a-gguf).

Prebuilt `.rad` containers are listed in the [model catalog](https://radiance.stilldeadco.de/models/)
and on Hugging Face. Check the quantisation format before downloading, see
[Model compatibility](#model-compatibility-on-rdna3-gfx1101).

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

# Qwen4-35B-A3B IQ4R-V4 with the DFlash2 drafter (42.8 GB).
docker compose run --rm $HFGET radiance-convert \
  davetha/Qwen4-35B-A3B-Radiance-IQ4R-V4-DFlash2 /models/qwen4-35b-a3b-iq4r-v4-df2

# LiquidAI d1-2B, bf16 and int8 files (5.7 GB). Point `model:` at the file you want.
docker compose run --rm $HFGET radiance-convert \
  NeuralNotwerk/d1-2B-Radiance /models/d1-2b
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

LiquidAI d1-2B cannot be converted from its release directly: `rad-convert` stops with "no
architecture plugin claims 'lfm3vl'". Use the prebuilt container above. To rebuild it, follow
the `conversion/` scripts in
[NeuralNotwerk/d1-2B-Radiance](https://huggingface.co/NeuralNotwerk/d1-2B-Radiance), which
extract the language model first.

Useful options (`rad-convert --help` and upstream
[TOOLS.md](https://codeberg.org/StillDeadcode/radiance/src/branch/main/docs/TOOLS.md)):

- `--plan-only` prints the plan for every weight and stops without writing anything: a
  quick check that the recipe fits the checkpoint. It does not prove that your GPU has
  the kernels to serve the result.
- `--gpus 0` lets the quantisers use the card, `--cpu` forces the host path.
- `--max-ctx N` / `--max-seqs N` set the bounds the kernel coverage check runs at. If a
  conversion is refused for a kernel that only wider batches use, lower them to match
  your `max-model-len` and `max-num-seqs`.

### Convert a GGUF

`rad-convert` also packs a `.gguf` (or a split one, given by its first part), but in 2.12.0
only a few architectures accept quantised GGUFs: Ling 3.0, Hy-Memory and Qwen4 / Qwen3.8-Flash-Next.
The Gemma and Qwen 3.6 GGUFs of the llama-swap template are refused with "no architecture
plugin claims ... at quantisation 'gguf_ftype_15'": use a prebuilt container or the Hugging
Face checkpoint for those. Put a supported file into `./sources` and check it with
`--plan-only` first:

```shell
docker compose run --rm radiance-convert /sources/<model>.gguf -o /models/<model>.rad
```

### Inspect a container

```shell
docker compose run --rm --entrypoint rad-info radiance-convert /models/gemma4-12b-i8g.rad
```

## Model compatibility on RDNA3 (gfx1101)

Checked for image 2.12.0, an RX 7800 XT (16 GiB) and 128 GiB of host RAM. **Nothing below
has been run on an RX 7800 XT.** The evidence levels are:

- **Run on RDNA3:** someone reported it working on an RX 7900 XTX (`gfx1100`, 24 GiB). That
  card uses the same `gfx11-generic` kernels, but has more VRAM.
- **Resolves:** the 2.12.0 image found a GPU kernel for every operation of this model on a
  simulated `gfx1101`. This rules out "no kernel" startup errors. It does not show that the
  output is right, how fast it is, or that it fits.
- **Fit** is calculated from the container's tensor sizes, not measured.

| Model and container | Kernels | Fit in 16 GiB | Status |
| --- | --- | --- | --- |
| Qwen4-35B-A3B IQ4R-V4 + DFlash2 (`davetha/Qwen4-35B-A3B-Radiance-IQ4R-V4-DFlash2`) | Run on RDNA3, also with `expert_tiered`; resolves at 128K and 256K | With expert offload | Experimental, enabled |
| Qwen4-35B-A3B MX2.8 + DFlash2 (`davetha/Qwen4-35B-A3B-Radiance-MX2.8-DFlash2`) | Resolves | With a little expert offload | Experimental |
| Qwen4-35B-A3B IQ3R-V4 (`StillDeadcode/qwen4-35b-a3b-iqr-v4`) | Resolves | With expert offload | Experimental |
| Qwen4-35B-A3B IQ8R (own conversion) | Resolves | Heavy offload, 30.5 GiB of experts | Possible, IQ4R-V4 is the better choice |
| Gemma 4 12B i8g (own conversion) | Resolves | Yes, about 13 GiB plus KV | Experimental, enabled |
| Gemma 4 E4B w4a8 (own conversion) | Resolves | Yes | Experimental, quality unchecked |
| Gemma 4 26B-A4B IQ8R (`1337Hero/gemma4-26b-a4b-iq8r-radiance`) | Resolves | Heavy offload, 28.6 GiB of experts | Experimental, expect it to be slow |
| Muse Glimmer 1.5 30B IQ4R (`Danielkgr/Muse-Glimmer-1.5-30B-IQ4R-Radiance`) | Run on RDNA3 (24 GiB); needs 2.12.0+ | Only without drafter and vision, about 14 GiB | Experimental |
| Muse Glimmer 1.5 30B IQ8R | Resolves | No, 24.8 GiB dense trunk | Unsupported on 16 GiB |
| MiniCPM5-2B IQ8R (`StillDeadcode/minicpm5-2b-iq8r`) | Resolves | Yes | Experimental, enabled |
| LiquidAI d1-2B bf16 / IQ8R (`NeuralNotwerk/d1-2B-Radiance`) | Resolves with `kv-cache-dtype: bf16` only | Yes | Experimental, enabled |
| Qwen3-Embedding-0.6B, HF checkpoint or `nuvoid/radiance-qwen3-embedding-0.6b-iq8r` | Resolves | Yes | Experimental |
| nomic-embed-text-v2-moe (`nuvoid/radiance-nomic-embed-text-v2-moe-bf16`) | Resolves | Yes | Experimental |
| Any EXL3-V3 / KTQ container (`exl3i`, `ktqi`), e.g. `keptn/gemma4-12b-exl3` | No kernels | - | Unsupported |

### IQR-V4 and EXL3-V3 are different formats

- **IQR-V4** (`iq2r` to `iq6r`, `mx*`) is built into Radiance. Its RDNA3 kernels are in
  `libr3d`, which the official image ships. No build flags, patches or plugins are needed.
- **EXL3-V3 / KTQ** needs [out-of-tree plugins](https://codeberg.org/keptn42/radiance-ktq)
  that are written and built for RDNA4 (`gfx12`) only. A different build flag does not help:
  there are no RDNA3 kernels to compile. Plain `EXL3` repositories for ExLlamaV3 / TabbyAPI
  are yet another format.

"R9700" or "RDNA4" on a Hugging Face card usually names the author's test machine. The
format decides whether it can work here. One public
[RX 7800 XT benchmark](https://llm-bench.io/benchmarks/cmxhzein702r401mo9utx2fq2) lists an
"EXL3-4.5bpw" model; it names no version, plugin or file, and could not be confirmed.

### Qwen4-35B-A3B memory at 128K and 256K

Calculated for IQ4R-V4 + DFlash2 with `i8` KV, one full-length session and
`max-num-batched-tokens: 2048`:

| | 128K | 256K |
| --- | --- | --- |
| Trunk, head and drafter | 2.5 GiB | 2.5 GiB |
| Work buffers | 0.8 GiB | 1.1 GiB |
| KV cache | 1.3 GiB | 2.7 GiB |
| Recurrent state (estimate) | 0.3 GiB | 0.3 GiB |
| Left for experts, of about 15.7 GiB | about 10.7 GiB | about 9.1 GiB |
| IQ4R-V4 experts (16.4 GiB) that fit in VRAM | about 65% | about 55% |
| MX2.8 experts (11.8 GiB) that fit in VRAM | about 90% | about 77% |

The rest of the experts are read over PCIe, so throughput depends on the link and on how
often the prompt needs them. Host RAM holds the expert pool (24 GiB), the n-gram table
(19 GiB) and the checkpoints (2 GiB), about 45 GiB pinned. `amdgpu` allows roughly 124 GiB
on a 128 GiB host. With less RAM, set `ngram-placement: disk` and lower `host-pool-mib`.

Expert offload was
[measured on one RX 7900 XTX](https://codeberg.org/StillDeadcode/radiance/issues/905) with
IQ4R-V4 at 32K, where the output matched the reference. Leave `prefill-span-pass` unset: its
`step` mode corrupted the output in that report (upstream says this is fixed).

### Known issues in 2.12.0

- [#1627](https://codeberg.org/StillDeadcode/radiance/issues/1627): the server can abort when
  an `expert_tiered` model takes VRAM from an idle model. The template avoids this by keeping
  all models in one `exclusive` group. The issue suggests `flex: {experts: {max-mib: 0}}`
  instead; do not combine that with a large `host-pool-mib`, because it also stops the
  experts from moving back into free VRAM.
- [#1618](https://codeberg.org/StillDeadcode/radiance/issues/1618),
  [#1573](https://codeberg.org/StillDeadcode/radiance/issues/1573): worse long-context
  accuracy and repetition loops with Qwen4 since 2.10, reported on RDNA4. In #1618,
  `kv-cache-dtype: bf16` with `checkpoint-dtype: f32` restored long-context accuracy. It
  doubles the KV cache.

### First run on the card

1. Start with `minicpm5-2b`, then `qwen4-35b-a3b`.
2. Read the startup report in `docker compose logs radiance`: it lists the VRAM, host pool
   and KV sizes. `resolved to no kernel` means a missing kernel, not a memory problem.
3. If Qwen4 runs out of VRAM, lower `max-model-len` or `max-num-seqs`, or raise
   `gpu-headroom-mib` when a desktop uses the card.

## Configuration and reload

`config/radiance.yaml` is read at start and is **not** watched. After editing `models:`,
`defaults:` or the tunable `scheduler:` keys:

```shell
docker compose exec radiance busybox kill -HUP 1
```

Do not use `docker compose kill -s SIGHUP`: Docker then treats the container as stopped by
hand and does not restart it after a crash.

`POST /admin/reload` with the key does the same. `POST /admin/reload/check` validates a candidate file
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
