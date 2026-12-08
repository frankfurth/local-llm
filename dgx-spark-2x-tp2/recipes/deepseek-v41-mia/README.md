# Recipe: DeepSeek-V4.1-Flash-1017, Mia EXL3-EAQ 2.9 bpw on TensorFold (TP2)

Results: [`../../results/deepseek-v41-mia.md`](../../results/deepseek-v41-mia.md). Hardware: [`../../hardware.md`](../../hardware.md).
The LibertAIDAI run uses the same recipe, engine and image with other weights:
[`../deepseek-v41-libertaidai/`](../deepseek-v41-libertaidai/README.md).

## Components

| Component | Pin | Public source |
|---|---|---|
| Recipe | Elevatormusic/DeepSeek-V4.1-Flash-1017-EXL3-TensorFold-2x-DGX-Spark @ `32ae9523d5dddb5f8285c8d9e3b63aafe2f3b379` (release 1.1.1) | <https://github.com/Elevatormusic/DeepSeek-V4.1-Flash-1017-EXL3-TensorFold-2x-DGX-Spark> |
| Engine | Elevatormusic/TensorFold @ `cb4ceaff2b8cc0583a1377ce4329bbb1291ced0e` (tag `dsv41-1.1.1`) | <https://github.com/Elevatormusic/TensorFold> |
| Image | `tensorfold-dsv41:cb4ceaff2b8c`, built locally from the recipe's unchanged Dockerfile on `nvcr.io/nvidia/pytorch:26.07-py3`; local image id `sha256:62f077917ead44d42ffd41dad253a35e273abf0b2f0b6a8e98aee4344a119548` | build it with the recipe; no registry digest |
| Weights | `Mia-AiLab/DeepSeek-V4.1-Flash-1017-EXL3-EAQ-v1-2.9-bpw` @ `45ee5d0fd106c94a3d77f721e09cbb2f50e5a16b` (39 files, 196.2 GiB) | Hugging Face |
| Engram | shards 47 and 48 of `deepseek-ai/DeepSeek-V4.1-Flash-1017` @ `1bae0e1088993b9b82de08f59de5be5a34e42170` | Hugging Face |
| Chat template | sha256 `defbdfc2a28ea921d9ad4c6be7244fa82c53f6d552507527a944ad4cbdd24a6d` (11,780 bytes), placed in the model directory as `chat_template.jinja` | the recipe's `scripts/patch_template.py` produces it; the recipe states the same output SHA-256 |
| Compiled caches | four CUDA extensions, Triton and CUDA JIT caches under `/cache` | built on first start (can take up to the recipe's 60-minute start limit) |

**Not fully reproducible:**
- **image**: local build; there is no registry digest. Building the recipe's Dockerfile at the pin above should
  give the same software; the local image id is only useful for comparison on your own build.

## Deviations from the recipe

| Recipe | Our run | Why |
|---|---|---|
| weight pack LibertAIDAI `afc7aa0a` (the recipe's published numbers) | Mia `45ee5d0f` | we compared both packs; LibertAIDAI is the separate run |
| rank cache `/cache/tf-ds-rank` | off (`TF_DS_RANK_CACHE=` empty) | disk budget |
| NVMe prompt spill 64 GiB | 0 | disk budget; the in-RAM prompt cache stays on |
| both ConnectX-7 RDMA ports | one port | only one rail is cabled |
| kernel `7.0.0-1019-nvidia`, driver `580.178.04` or newer | `6.17.0-1032-nvidia`, `580.173.02` | same platform for all candidates |
| `--cgroup-parent tensorfold.slice` | `--memory 118g --memory-swap 118g` | equivalent hard limit per container |
| host tunings persistent | applied at runtime only, reverted afterwards | no permanent host changes |
| flags from the recipe's `.env` | flags passed explicitly | same values, easier to record |

## Host tunings (from the recipe, runtime only)

```bash
sysctl -w vm.swappiness=10 vm.compaction_proactiveness=0 vm.extfrag_threshold=500 \
          vm.min_free_kbytes=1048576 vm.watermark_scale_factor=25
echo never > /sys/kernel/mm/transparent_hugepage/enabled
echo never > /sys/kernel/mm/transparent_hugepage/defrag
```

An OOM guard (`earlyoom` 1.7: SIGTERM below 1 GiB, SIGKILL below 0.5 GiB available, TensorFold preferred) ran
during the measurements and never fired. RoCE: netdev MTU 9000, active RoCE MTU 4096, as the recipe requires.

## Start

Per rank (`--rank 0` on the head, `--rank 1` on the worker; only the rank and the mount sources differ):

```bash
docker run -d --restart no --gpus all --network host --ipc host --shm-size 32g --oom-score-adj 1000 \
  --memory 118g --memory-swap 118g --ulimit memlock=-1 --ulimit stack=67108864 \
  --device /dev/infiniband --cap-add IPC_LOCK --cap-add SYS_PTRACE \
  -v <MODEL_DIR>:/model:ro -v <ENGRAM_DIR>:/engram:ro -v <CACHE_DIR>:/cache \
  -e TF_DS_REPLAY=1 -e TF_DS_REPLAY_FLOOR=1 -e TF_DS_PREFILL_CHUNK=2048 -e TF_DS_RANK_CACHE= \
  -e TF_DS_WARM_LENGTHS=1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,33,131,514,1024,2113 \
  -e TF_DS_ENGRAM=/engram -e TF_DS_SPILL_GIB=0 -e TF_DS_SPILL_DIR=/cache/tf-ds-spill -e TF_DS_ENGRAM_DONTNEED=1 \
  -e TF_DS_MEM_FLOOR_GIB=1.5 -e TF_DROP_UNOFFERED_TOOL_CALLS=1 -e TRITON_CACHE_DIR=/cache/triton \
  -e CUDA_CACHE_PATH=/cache/nv -e TORCH_EXTENSIONS_DIR=/cache/torch_extensions \
  -e TF_RDMA_DEVICES=<HCA> -e TF_RDMA_GID_INDEX=3 -e NCCL_IB_HCA=<HCA> -e NCCL_IB_GID_INDEX=3 \
  -e NCCL_SOCKET_IFNAME=<IFACE> -e HF_HUB_OFFLINE=1 -e MAX_JOBS=2 \
  --entrypoint tensorfold tensorfold-dsv41:cb4ceaff2b8c \
  serve /model --tp 2 --rank 0 --master <HEAD_IP> --host 127.0.0.1 --port 8888 \
  --name DeepSeek-V4.1-Flash-1017 --context 1048576 --vision --parallel 4 --mtp-drafts 5 \
  --temperature 1.0 --top-p 1.0 --no-thinking --no-update-check
```

- `<MODEL_DIR>` holds the weight pack plus `chat_template.jinja`; `<ENGRAM_DIR>` the two engram shards.
- The server binds to loopback without authentication; put your own authenticating proxy in front if needed.
- `TF_SEED` and `TENSORFOLD_SEED_SALT` stay unset: TensorFold derives the seed from the prompt (salt 0), so
  identical requests give identical answers.
- Measured: 98.9 GiB weights per rank, layers loaded after 211 s, head ready after 369 s, worker after 351 s;
  allocator ceiling about 106 GiB per rank. Lowest `MemAvailable` under mixed load: 2.5 GiB head, 3.5 GiB worker.

## Thinking

| Mode | Request | Verified |
|---|---|---|
| off | `chat_template_kwargs: {"thinking": false, "enable_thinking": false}` (also the server default) | 0 reasoning tokens |
| high | `chat_template_kwargs: {"thinking": true, "enable_thinking": true}`; on this engine "on" without an effort field already means high, `reasoning_effort: "high"` gives the same | 32 reasoning tokens in the settings probe |

Pitfall: `reasoning_effort: "low"` sent alone switches thinking on (26 reasoning tokens) although the server default
is off. With explicit false/false it stays off.
