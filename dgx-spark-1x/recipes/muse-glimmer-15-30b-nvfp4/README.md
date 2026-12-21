# Recipe: Muse-Glimmer-1.5-30B-NVFP4 with the DFlash-2 drafter on vLLM `main` (one Spark)

Results: [`../../results/muse-glimmer-15-30b-nvfp4.md`](../../results/muse-glimmer-15-30b-nvfp4.md). Hardware: [`../../hardware.md`](../../hardware.md) (node 2).

## Components

| Component | Pin | Public source |
|---|---|---|
| Weights | `meta-models/Muse-Glimmer-1.5-30B-NVFP4` @ `10be8b0abc62ea899ac715f7d9ad29517b203604` (18 files, 17,430,148,363 bytes) | Hugging Face |
| Drafter | `meta-models/Muse-Glimmer-1.5-30B-NVFP4-assistant` @ `29586efd3008f8df8f0c6fd573ec283e3cd85e43` (8 files, 1,870,271,176 bytes) | Hugging Face |
| Image | the same vLLM nightly as the Qwen4 NVFP4 runs: `vllm/vllm-openai` nightly `9192bb29`, digest `sha256:43bebe5114bc6957305a49506f7b51b02a9fb0acbc2ebf1e3bc5072d0aece27a`, vLLM `0.36.0rc1.dev409+g9192bb291` | Docker Hub |
| Model code | `vllm/model_executor/models/muse_glimmer.py` from draft PR [vllm#75696](https://github.com/vllm-project/vllm/pull/75696) @ `6194ca62d3446aa0405454cd3baf69d51966e865` (SHA-256 `011a7fa3…f650d963`), mounted read-only over the image's file | GitHub |
| Recipe | vLLM command of the publisher's getting-started guide, plus the optional DFlash-2 flag | Hugging Face |

Size and LFS SHA-256 of every weights and drafter file were checked.

The nightly already knows Glimmer 1.0 and the drafter type `DFlash2DraftModel`. What 1.5 needs (ij position encoding
for images, the quantized vision encoder, 4-bit embeddings, video) is only in the draft PR. The PR changes only
`muse_glimmer.py`, and the image's copy of that file is bit-identical to the PR's base `82ff3662`.

**Not fully reproducible:**
- **model code**: a draft pull request, not merged; its head may move. The commit above is the one we ran.

## Start

```bash
docker run -d --restart no --gpus all --ipc host --shm-size 16g --ulimit memlock=-1 --ulimit stack=67108864 \
  -p 127.0.0.1:8888:8000 -e HF_HUB_OFFLINE=1 \
  -v <MODEL_DIR>:/models/glimmer:ro -v <DRAFTER_DIR>:/models/glimmer-assistant:ro \
  -v <PR_FILE>:/usr/local/lib/python3.14/dist-packages/vllm/model_executor/models/muse_glimmer.py:ro \
  vllm/vllm-openai@sha256:43bebe5114bc6957305a49506f7b51b02a9fb0acbc2ebf1e3bc5072d0aece27a \
  /models/glimmer --served-model-name muse-glimmer-1.5 --host 0.0.0.0 --port 8000 --api-key "$API_KEY" \
  --kv-cache-dtype auto --max-model-len 131072 --max-num-seqs 4 --gpu-memory-utilization 0.60 \
  --enable-prefix-caching --enable-auto-tool-choice --tool-call-parser muse_glimmer --reasoning-parser muse_glimmer \
  --speculative-config '{"method":"dflash","model":"/models/glimmer-assistant","num_speculative_tokens":15}'
```

Measured: start in about 5 minutes, weights 18.48 GiB, KV pool 2.40 M tokens (BF16 KV). Feed-forward layers run on
FlashInfer CUTLASS NVFP4, attention projections and `lm_head` on Marlin (W4A16), the vision encoder on MXFP8. The
drafter receives no image embeddings and drafts from text only (vLLM warning). Without the drafter the KV pool is
2.97 M tokens.

## Thinking

The chat template has no off switch, only `reasoning_effort` `low`, `medium`, `high` and `xhigh` (default). It ignores
`enable_thinking: false`; such a request thinks at `xhigh`. Every request in these runs was sent with
`reasoning_effort: "low"` (the template writes "Reasoning strength: 8" into the system prompt), so all numbers include
thinking tokens.
