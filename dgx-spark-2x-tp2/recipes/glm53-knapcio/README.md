# Recipe: GLM-5.3-Flash NVFP4 on the knapcio stack (vLLM, TP2)

Results: [`../../results/glm53-knapcio.md`](../../results/glm53-knapcio.md). Hardware: [`../../hardware.md`](../../hardware.md).

## Components

| Component | Pin | Public source |
|---|---|---|
| Stack (overlays, profile, scripts) | knapcio/GLM-5.3-Flash-4x-DGX-Spark-TP4 @ `770d1153062aa916b06591411c61d5c593ea0f03` (MIT) | <https://github.com/knapcio/GLM-5.3-Flash-4x-DGX-Spark-TP4> |
| Its origin | TP2 recipe by tonyd2wild | <https://github.com/tonyd2wild/GLM-5.3-Flash-NVFP4-DFlash2-2x-DGX-Spark> |
| vLLM | `0.1.dev20051+g487ecf187` = vllm-project/vllm `487ecf187d3dfe74d2cf6119a92881dba403c219` | <https://github.com/vllm-project/vllm> |
| Image | local build from knapcio's `Dockerfile.roce` (base `ghcr.io/tonyd2wild/vllm-glm53-flash@sha256:4def0ef6…` at the pin above); our build has config digest `sha256:8f190d5bbda5a49f4b9eb867722bb64f53805297730160ecf977264f44c8a7b4`, 58 layers | build it yourself; **build commit not recorded** |
| Base weights | `nvidia/GLM-5.3-Flash-NVFP4` @ `1d00738646cbb0c6d0a9eb403dac5f366f1473a7` (MIT) | Hugging Face |
| Dense replacement `lossless8` | dense layers at 8 bit, 39 of 45 files identical to the NVIDIA base; our `config.json` sha256 `f14dc13c…` | `scripts/build_lossless8.sh` in the knapcio repo |
| Drafter | `incoai/GLM-5.3-Flash-DFlash2` (BF16, Apache-2.0 since revision `6cc6c481`), converted to FP8 blocks | `scripts/drafter_fp8.py` in the knapcio repo |
| Engine profile | knapcio `profiles/current.env`, sha256 `ceb1f5ded2d6a7d9…` (identical to the pin above) | knapcio repo |
| Overlays | all of knapcio's `overlay/` (incl. `glm_prefill_sched.py` `0987105f…`, `glm_levers_sched.py` `b3d1127b…`, identical to the pin) | knapcio repo; not copied here |
| Chat template | [`chat_template_thinking_switch.jinja`](chat_template_thinking_switch.jinja), ours, see below | this folder |
| Tool parser | [`glm47_moe.patch`](glm47_moe.patch) against `vllm/parser/glm47_moe.py` of the vLLM commit above | this folder |

**Not fully reproducible:**
- **image**: built locally on 9 October 2026 from knapcio's `Dockerfile.roce`; the knapcio commit it was built from
  was not recorded and the image labels say `revision unknown`. Building `Dockerfile.roce` at the pin above gives
  a comparable image; compare its config digest with ours.
- **dense replacement and FP8 drafter**: produced locally with knapcio's scripts. The scripts are public; we did not
  verify that a rebuild is byte-identical. Hashes for comparison: dense `config.json` `f14dc13c…`.
- **TP2 start script**: we ported knapcio's TP4 start script to two nodes; that port is not published. The command
  line and environment below were recorded from the running engine and are what you need to rebuild it.

## Our changes to the upstream stack

1. **Chat template with a thinking switch.** GLM-5.3-Flash's original template always opens `<think>` and has no
   off switch: with a small `max_tokens` the visible answer came back empty, and with `enable_thinking: false` the
   reasoning plan ended up in the content. Our template thinks only with `enable_thinking: true`; together with the
   server default `enable_thinking: false` the model does not think unless asked. `reasoning_effort` low / high /
   max work as in the original, `medium` maps to high, none means low.
   - Original: `chat_template.jinja` of `nvidia/GLM-5.3-Flash-NVFP4` (identical at revisions `09b04e5e` and
     `1d007386`), sha256 `34d5ee66b12fa6446cdae131c352b8f68cd85369e0e6fda115583805fada3891`.
   - Template used in the runs: sha256 `3d60d078fd171db1d9da12d6bd116bd810e461e5c8c1cd1dd019215febca1e48`.
   - Published template: sha256 `c4d9435ada7ffa850d54ae378295b2802fee4afa3066ba006bf5149414325e45`. It differs from the
     template used in the runs only in the header comment and the name of one internal variable
     (`thinking_on`); 144 render cases (four conversations, with and without tools, thinking on/off/unset,
     every effort value) give byte-identical prompts.
   - medium and high render identically; low differs.
2. **Tool parser patch** ([`glm47_moe.patch`](glm47_moe.patch), Apache-2.0 like the file it patches):
   - `validate_tool_names=False`: a call to a tool name the request did not declare arrives as `tool_calls`
     instead of disappearing silently (agents with dynamic tool lists need that).
   - With `tool_choice: "none"` or no tools, tool-call syntax the model writes anyway is returned as text instead
     of being swallowed.
3. `--limit-mm-per-prompt` image 4 instead of 2 (three images returned HTTP 400), and
   `--exclude-tools-when-tool-choice-none`.
4. Tensor parallel 2 instead of 4.

## Start

Rank 0 (rank 1 adds `--headless --node-rank 1`). Mounts: the `lossless8` directory as `/model`, the FP8 drafter as
`/draft`, the knapcio checkout as `/overlay` (its overlay files are mounted over the matching vLLM modules as
knapcio's start script does), our template as `/overlay/chat_template_thinking_switch.jinja`, the patched parser
over `vllm/parser/glm47_moe.py`.

```bash
vllm serve /model --served-model-name glm-5.3-flash --dtype bfloat16 \
  --tensor-parallel-size 2 --nnodes 2 --node-rank 0 --master-addr <HEAD_IP> --master-port 29669 \
  --distributed-executor-backend mp --max-model-len 262144 --kv-cache-dtype fp8_e4m3 \
  --kv-cache-memory-bytes 6442450944 --gpu-memory-utilization 0.85 --max-num-seqs 32 \
  --max-num-batched-tokens 6919 --block-size 2304 \
  --moe-backend marlin --linear-backend marlin --enable-prefix-caching --enable-chunked-prefill \
  --no-enable-flashinfer-autotune --enable-auto-tool-choice --tool-call-parser glm47 --reasoning-parser glm45 \
  --chat-template /overlay/chat_template_thinking_switch.jinja \
  --default-chat-template-kwargs '{"reasoning_effort":"default","enable_thinking":false}' \
  --exclude-tools-when-tool-choice-none --host <BIND_ADDR> --port 8890 --disable-custom-all-reduce \
  --speculative-config '{"method":"dflash","model":"/draft","num_speculative_tokens":7,"kv_cache_dtype":"auto","num_speculative_tokens_per_batch_size":[[1,1,7],[2,2,5],[3,27,3],[28,28,6],[29,29,4],[30,30,2],[31,32,1]],"rejection_sample_method":"standard"}' \
  --scheduler-cls glm_levers_sched.LeversScheduler \
  --compilation-config '{"mode":0,"cudagraph_mode":"FULL_DECODE_ONLY","max_cudagraph_capture_size":128}' \
  --limit-mm-per-prompt '{"image":4,"video":0}' --mm-processor-cache-gb 1 \
  --mm-processor-kwargs '{"max_pixels":6422528,"max_image_tokens":4096}' \
  --api-key "$API_KEY"
```

Environment (besides knapcio's `profiles/current.env`, which sets about 60 `GLM_*` scheduler and kernel knobs):

```bash
NCCL_NET=IB NCCL_IB_HCA==<HCA> NCCL_SOCKET_IFNAME==<IFACE> NCCL_IB_GID_INDEX=3 NCCL_IB_ROCE_VERSION_NUM=2
NCCL_MIN_NCHANNELS=4 NCCL_MAX_NCHANNELS=4 NCCL_NVLS_ENABLE=0 NCCL_CUMEM_ENABLE=0 NCCL_IB_MERGE_NICS=0
NCCL_CROSS_NIC=0 NCCL_NET_PLUGIN=none VLLM_HOST_IP=<SELF_IP> GLM_ROCE_ALLREDUCE=1
PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True VLLM_TEST_FORCE_FP8_MARLIN=1
VLLM_DISABLED_KERNELS=FlashInferCutlassMxfp8LinearKernel,FlashInferCutedslMxfp8LinearKernel
GLM_PREFILL_CADENCE=8 GLM_PREFILL_CADENCE_WHEN_QUEUED=1
```

- The recorded command passed the API key through the environment; `--api-key` is the equivalent flag.
- The `--compilation-config` above lists the keys that matter; the full recorded value is longer.
- **RoCE GID index:** after a link loss on the QSFP cable (for example the other node rebooting) the RoCE v2
  address can move from GID index 3 to 4, and the engine then fails with `ibv_modify_qp … Invalid argument`.
  Check which index carries the IPv4 address of `<IFACE>` before every start.
- Start time: about 4–8 minutes with warm compile caches, up to about 17 minutes fully cold.
- Memory: KV pool 6 GiB per rank (about 560k tokens). Lowest `MemAvailable` during the full suite: 4.9 GiB on
  rank 0, 6.3 GiB on rank 1; no OOM.

## Thinking

| Mode | Request | Verified |
|---|---|---|
| off | nothing, or `enable_thinking: false` | 0 reasoning characters |
| high | `chat_template_kwargs: {"enable_thinking": true}` plus `reasoning_effort: "high"` | 42 characters / 27 reasoning tokens in the settings probe |

## Tested option: `--long-prefill-token-threshold 4608`

Without it, short requests wait behind a long prompt that is being prefilled. With it, every scheduler step
prefills at most 4,608 tokens of the long prompt, so short requests start at once. Measured on the same day
against a baseline without the flag (3 probes each):

| Criterion | without | with 4608 |
|---|---|---|
| 3 short JSON requests next to a cold 90k prompt | 9/9 timeout at 30 s | 9/9 valid, 9.3–12.7 s |
| 90k prompt alone | 59.5 s | 63.4 s (+6.5 %) |
| Tool hardmode off / high | 89.0 / 87.6 (full run, previous day) | 88.3 / 88.3 |
| 4 parallel, sum tok/s | 102.2 (previous day) | 96.6 (−5 %) |

Diagnostic run without the flag and a 120 s client timeout: the short requests finished after 53.8–55.0 s.
The flag removes the timeouts but does not reach a 5 s target: each step of a short request also computes
4,608 tokens of the long prompt, about 3.2 s per step. It was tested only, not used for the main results.
