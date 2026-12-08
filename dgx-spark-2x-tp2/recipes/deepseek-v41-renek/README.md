# Recipe: DeepSeek-V4.1-Flash-1017, renek EXL3 2.75 bpw on vLLM-EXL3 (TP2)

Results: [`../../results/deepseek-v41-renek.md`](../../results/deepseek-v41-renek.md). Hardware: [`../../hardware.md`](../../hardware.md).

## Components

| Component | Pin | Public source |
|---|---|---|
| Recipe | HeNryous/deepseek-v41-1017-dgx-spark @ `382071728ce69700b28e7a5ea197ab0a48b2232c` (`serve/serve_example.sh`, Apache-2.0) | <https://github.com/HeNryous/deepseek-v41-1017-dgx-spark> |
| Launcher environment | sudoingX/dgx-spark-deepseek-v41 @ `cc59c3609e8e671418f39eb92aa16b0e4f770b77` (`scripts/launch/dsv41_tp2.sh`, Apache-2.0) | <https://github.com/sudoingX/dgx-spark-deepseek-v41> |
| Image | `ghcr.io/henryous/deepseek-v41-1017-dgx-spark:v24`, manifest `sha256:a796b0515cf6245f95cd97e2f5d12d000e7d99ad475d53d4dc21a0bc9a68cc81`, config `sha256:709f3991d0d3966608cfa1e59cd03bd8d9796467b1c307ecfcbc01adb9e7291e`, 65 layers (Apache-2.0); inside: vLLM `0.31.1.dev0+g6e517b15.dsv41gb10`, exllamav3 1.6.0 | GHCR |
| Weights | `HeNryous/DeepSeek-V4.1-Flash-1017-EXL3-2.75bpw-DGX-Spark` @ `f53132cb17e18a5a9ddd7f213965912a575f0dd5` (MIT; 190 files, 198,782,567,360 bytes) | Hugging Face |
| Engram | shards 47 and 48 of `deepseek-ai/DeepSeek-V4.1-Flash-1017` @ `1bae0e1088993b9b82de08f59de5be5a34e42170` | Hugging Face |
| Drafter Markov cache | `data/dspark/markov_top_tokens.json` of the launcher repo at the pin above, sha256 `0b6e71e638abd5abce2db433965bb5ff523cbbe92ed7ae54324a50ccaeffa19a` | launcher repo; not copied here |
| Chat format | the image's built-in Python encoder `vllm/tokenizers/deepseek_v41_encoding.py`, sha256 `abfe2a1aa76d235bad273fe144d18919d8ef77c3709857bb523ef69f75cdfc6b`; no Jinja template | inside the image |

Everything the start needs has a public source, and the run can be repeated with the scripts below.

**Not fully reproducible:** **image build**: the image is pullable by digest, but the source commit it was built
from is not pinned, so it cannot be rebuilt from source.

## Files in this folder

| File | What it does |
|---|---|
| [`renek_fetch.py`](renek_fetch.py) | downloads the weight package (`manifest` + `download`) or the image (`image` + `download`) with a shared bandwidth budget (`--mibs`, default 50 MiB/s), `fdatasync` and cache dropping every 64 MiB, and verifies every file (LFS SHA-256 or git blob id); writes `PACKET_COMPLETE` only when all files verify. Tests: `python3 -m unittest test_renek_fetch` (offline) |
| [`prepare-views.sh`](prepare-views.sh) | builds the model view from hard links (package + engram shards 47/48) without copying weights; `verify` checks all sizes |
| [`cache-flusher.sh`](cache-flusher.sh) | keeps the page cache small while the weights load (see the comment in the file: on GB10 a growing page cache can hang the host) |
| [`start-rank.sh`](start-rank.sh) | `check` names every missing dependency, `jit` builds the kernels once, `start` starts a rank, `prune` caps the KV offload files at 40 GB. Test: `bash test_start_rank.sh` |

```bash
# on both nodes
python3 renek_fetch.py manifest "$PKG_DIR" HeNryous/DeepSeek-V4.1-Flash-1017-EXL3-2.75bpw-DGX-Spark f53132cb17e18a5a9ddd7f213965912a575f0dd5
python3 renek_fetch.py download "$PKG_DIR" --mibs 50
mkdir -p "$PKG_DIR/cache" && curl -fL -o "$PKG_DIR/cache/markov_top_tokens.json" \
  https://raw.githubusercontent.com/sudoingX/dgx-spark-deepseek-v41/cc59c3609e8e671418f39eb92aa16b0e4f770b77/data/dspark/markov_top_tokens.json
docker pull ghcr.io/henryous/deepseek-v41-1017-dgx-spark@sha256:a796b0515cf6245f95cd97e2f5d12d000e7d99ad475d53d4dc21a0bc9a68cc81
PKG_DIR=... ENGRAM_DIR=... VIEW_DIR=... bash prepare-views.sh create
export PKG_DIR MODEL_DIR=$VIEW_DIR IFACE=<IFACE> HCA=<HCA> HEAD_IP=<HEAD_IP> SELF_IP=<SELF_IP>
bash start-rank.sh 0 check      # rank 1 on the worker
bash start-rank.sh 0 jit        # once per node, GPU free
bash start-rank.sh 1 start      # worker first
bash start-rank.sh 0 start
```

The server listens on `127.0.0.1:8888` without authentication; put your own authenticating proxy in front if
needed. In our run the worker read the model view over a read-only network mount and bound the two engram shards
from its local disk (`ENGRAM_DIR`).

## Deviations from the recipe

| Recipe | Our run | Why |
|---|---|---|
| both RDMA ports | one port | only one rail has an IPv4 address; upstream reports about 3 % faster loading with both |
| `0.0.0.0:8000` | `127.0.0.1:8888` | loopback only |
| thinking on by default | `--default-chat-template-kwargs '{"thinking":false}'` | same default for every candidate |
| no memory limit | `--memory 118g --memory-swap 118g --oom-score-adj 1000 --restart no` | protect the host |
| GPU clock locked at 2000 MHz | no lock, 2200 MHz cap (2184–2190 MHz under load) | same platform for all candidates |
| — | cache flusher and `drop_caches` before loading | GB10 page-cache hang |
| random `engine_id` | fixed `engine_id` | leftovers of the KV offload file can be cleaned up safely |
| upstream tips (4.5 GiB KV for a display reservation, X925 cap) | not adopted | headless nodes |
| image v24 | v24 (a later v32 exists) | v24 is what the recipe pins |

No host tunings: the recipe has none (THP stayed `madvise`, `vm.swappiness` 60).

## Measured

- Weights: 166.8 s on rank 0 (local disk), 249.5 s on rank 1 (network mount); 95.1 GiB per rank.
- API ready about 8 min 16 s after the container start. KV pool 3.5 GiB per rank = 1,824,938 tokens.
- Lowest `MemAvailable` over the whole run 1.8 GiB (rank 0) / 3.3 GiB (rank 1); no OOM.
- vLLM logs "Unknown vLLM environment variable" for several `VLLM_DSV41_*` variables; they take effect anyway.

## Thinking

| Mode | Request | Verified |
|---|---|---|
| off | server default plus `chat_template_kwargs: {"thinking": false, "enable_thinking": false}` | 0 reasoning characters |
| high | `chat_template_kwargs: {"thinking": true, "enable_thinking": true}` | 37 reasoning tokens in the settings probe |

The encoder reads `thinking = thinking or enable_thinking`. A top-level `reasoning_effort` switches thinking on, but
its level does not reach the encoder, which thinks at high; `reasoning_effort: "high"` gives the same as true/true.
`reasoning_effort: "low"` alone switches thinking on (19 reasoning tokens). `thinking_budget` is not supported.
