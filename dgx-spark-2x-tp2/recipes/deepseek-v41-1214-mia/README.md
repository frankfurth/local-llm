# Recipe: DeepSeek-V4.1-Flash-1214, Mia EXL3 2.9 bpw on TensorFold (TP2, MiaAI-Lab v1.4.6)

Results: [`../../results/deepseek-v41-1214-mia.md`](../../results/deepseek-v41-1214-mia.md). Hardware: [`../../hardware.md`](../../hardware.md).
This is a different recipe from the 1017 TensorFold runs ([`../deepseek-v41-mia/`](../deepseek-v41-mia/README.md)):
another base model, another engine commit and its own patch series. We ran the recipe's `start.sh` with our own
`scripts/local.sh`; everything not listed below stays at the recipe's defaults.

## Components

| Component | Pin | Public source |
|---|---|---|
| Recipe | MiaAI-Lab/DeepSeek-V4.1-Flash-1214-2x-DGX-Sparks @ `fc5cc7fc0a4b7a4b9310493dc545c15179cdc338` (tag `v1.4.6`) | <https://github.com/MiaAI-Lab/DeepSeek-V4.1-Flash-1214-2x-DGX-Sparks> |
| Engine | ashhart/TensorFold @ `83b5b7f186570f74066f31454b43f499d54a8628` plus the recipe's patch series `zig/patches-upstream/0001`–`0110`, Zig 0.17.0 | <https://github.com/ashhart/TensorFold> |
| Image | `tensorfold-dsv41:dsv41-mul1-tp2-b8fada8cbca9`, built locally from the recipe's unchanged Dockerfile and patches (base `nvcr.io/nvidia/pytorch:26.07-py3` per the recipe); local manifest list `sha256:2d1085a60188dfb3ab2b5548ec091bd5a965e8d748b9cf8bd58b1ea2c3997642`, config `sha256:31836908a6bfbbcf4ce3aa3de240f6d11793fe0c4a42f406ca279e0b87477345` | build it with the recipe; no registry digest |
| Weights | `Mia-AiLab/DeepSeek-V4.1-Flash-1214-EXL3-v3-2.9bpw` @ `8aa45ea4118eefed38765e226634c1ea4e34279a` (62 files, size and hash checked) | Hugging Face |
| Engram | shards 47 and 48 of `deepseek-ai/DeepSeek-V4.1-Flash-1214` @ `1589ebaad349c28fa53ee02584ff0b48c1728522`, packed locally per rank by the recipe | Hugging Face |
| Compiled caches and prepared weights | built by the recipe's `prepare.sh` and on first start; the engine writes about 100 GiB of prepared weights per rank to local disk | – |

The same image was built on the head and copied to the worker; both hold the same layers.

**Not fully reproducible:**
- **image**: local build, no registry digest. Building the recipe's Dockerfile at the pin above should give the
  same software; the digests above only help to compare your own build.
- **probes**: the prompt-cache and sustained-load probes on the results page are not published.

## Deviations from the recipe

| Recipe | Our run | Why |
|---|---|---|
| `COMM_BACKEND=roce` (the recipe's own RoCE transport) | `nccl` | with `roce` the calibration prefill at boot failed with `PoolExhausted` on both ranks in the first run ([upstream issue #158](https://github.com/MiaAI-Lab/DeepSeek-V4.1-Flash-1214-2x-DGX-Sparks/issues/158)) |
| `SESSION_MARKS=0` | `1` | reuse a shared system prompt across new conversations |
| `PREFILL_OLDEST_PCT` unset | `25` | keep a share of each prefill round for the oldest prompt so long prompts do not starve behind short ones (the value the recipe suggests, [#238](https://github.com/MiaAI-Lab/DeepSeek-V4.1-Flash-1214-2x-DGX-Sparks/issues/238)) |
| `SESSION_DISK_GIB=64` | `24` per rank | disk budget on the worker |
| `THINKING=1`, `REASONING_EFFORT=high` | `THINKING=0`; "high" only through explicit request fields | same server default (off) for every candidate |
| `HOST=0.0.0.0` | `127.0.0.1`, no key | measured through a local tunnel only |
| checkpoint kept in full on both nodes | worker reads the head's checkpoint over a read-only network mount | disk space on the worker; prepared weights are still written locally per rank |
| dual-rail ConnectX-7 | one port | only one rail is cabled ([hardware](../../hardware.md)) |
| matched GPU clocks `-lgc 0,2200` | not re-checked after the kernel update | see [hardware](../../hardware.md) |

Pool (1,572,864 tokens), context (1,048,576), `PARALLEL=4`, `PREFILL_PIECES=1`, memory floors, CUDA graph and
program cache limits and the vision sidecar on the head are the v1.4.6 defaults.

## Start

```bash
# in the recipe checkout at v1.4.6; scripts/local.sh holds only the values that differ
cat > scripts/local.sh <<'EOF'
WORKER=<WORKER_IP>
FABRIC_PEER=<WORKER_IP>
MODEL_DIR=<MODEL_DIR>
WORKER_MODEL_DIR=<WORKER_MODEL_DIR>
HOST=127.0.0.1
PORT=8888
THINKING=0
SESSION_DISK_GIB=24
COMM_BACKEND=nccl
SESSION_MARKS=1
PREFILL_OLDEST_PCT=25
EOF
./scripts/prepare.sh
./start.sh
```

- We also pointed the cache and state directories (`CACHE_ROOT`, `STATE_DIR` and the worker's engram, asset,
  prepared-weight, session and runtime-cache directories) at our own paths; that changes no behaviour.
- The server binds to loopback without authentication; put your own authenticating proxy in front if needed.
- Measured: `MemAvailable` after load 6.6 GiB on the head and 6.8 GiB on the worker (the recipe's memory guard
  floor is 2.0 GiB); lowest value on the head during the measurements 3.88 GiB.

## Thinking

| Mode | Request | Verified |
|---|---|---|
| off | `chat_template_kwargs: {"thinking": false, "enable_thinking": false}` (also the server default) | 0 reasoning tokens |
| high | `chat_template_kwargs: {"thinking": true, "enable_thinking": true}`, `reasoning_effort: "high"` | 18 reasoning tokens in the settings probe |

Pitfall, as with 1017: `reasoning_effort: "low"` sent alone switches thinking on (29 reasoning tokens) although the
server default is off. With explicit false/false it stays off.

## Earlier recipe versions

The run of 15/16 December used two earlier commits of the same recipe with the same weights and engram:

| Version | Recipe commit | Image | Differences to the recipe defaults of that commit |
|---|---|---|---|
| f740dc9d | `f740dc9de257266fe952ec2173fe01d8b4baa88d` | `tensorfold-dsv41:dsv41-mul1-tp2-c2340e605303` | memory floors 3.5 / 2.5 / 2.0 GiB (floor, hard floor, serve dip) instead of 5 / 4: with the defaults the start failed with `PoolDoesNotFit`; `COMM_BACKEND=nccl`; `THINKING=0`; `SESSION_DISK_GIB=24`; loopback; worker checkpoint over the network mount |
| 67f7fe4b | `67f7fe4b014efc6c3b8cde50aacdd0ced9df83c7` | `tensorfold-dsv41:dsv41-mul1-tp2-9138fe74f19f` | as f740dc9d, but memory floors at the recipe's values (3.5 / 2.0 / 2.0 GiB), plus `KV_SPLIT=0` |

- Engine for both: TensorFold `83b5b7f1` with the patch series of the respective commit.
- f740dc9d starts with sessions off at four slots, so it has no prompt cache. 67f7fe4b enables sessions on every
  slot.
- Both images were local builds without a registry digest.
