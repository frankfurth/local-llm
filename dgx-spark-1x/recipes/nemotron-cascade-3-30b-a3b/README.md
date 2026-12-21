# Recipe: Nemotron-Labs-Cascade-3-30B-A3B BF16 on vLLM 0.35 (one Spark)

Results: [`../../results/nemotron-cascade-3-30b-a3b.md`](../../results/nemotron-cascade-3-30b-a3b.md). Hardware: [`../../hardware.md`](../../hardware.md) (node 3).

## Components

| Component | Pin | Public source |
|---|---|---|
| Weights | `nvidia/Nemotron-Labs-Cascade-3-30B-A3B` @ `69f8b672dd1512d2c3025183798d2276ef400c52` (BF16, 31 files, 63,175,434,438 bytes; size and LFS SHA-256 of every file checked) | Hugging Face |
| Reasoning parser | `scripts/nano_v3_reasoning_parser.py` from the same weights revision (14 lines, Apache 2.0) | Hugging Face |
| Engine | vLLM `0.35.0rc1` installed natively (no container) in a Python 3.12 environment we had built for another model on this node: the [Mistral 5 NemoChonk fork with the SM12x patch](https://github.com/mistral/Mistral5-NemoChonk-Preview/pull/7) @ `961a33537c7d7a41c9e11303f4cc7f331a185ec7`; torch 2.14.0+cu130, FlashInfer 0.7.6.post1, transformers 5.27.1, Triton 3.8.0 | GitHub |
| Recipe | vLLM command of the model card at the weights revision above, with the changes listed below | Hugging Face |

**Not fully reproducible:**
- **engine**: a fork build of vLLM, not a release. `NemotronHForCausalLM` is upstream vLLM code and the fork does not
  touch it, but the build is not pinned by a wheel hash here.

## Start

```bash
export VLLM_USE_DEEP_GEMM=0 TORCH_CUDA_ARCH_LIST=12.1 HF_HUB_OFFLINE=1
vllm serve <MODEL_DIR> --served-model-name nemotron-cascade-3 --host 127.0.0.1 --port 8888 --api-key "$API_KEY" \
  --dtype bfloat16 --attention-backend TRITON_ATTN --max-model-len 131072 --max-num-seqs 4 \
  --max-num-batched-tokens 32768 --gpu-memory-utilization 0.80 --enable-prefix-caching \
  --mamba-ssm-cache-dtype float32 \
  --reasoning-parser nano_v3 --reasoning-parser-plugin <MODEL_DIR>/scripts/nano_v3_reasoning_parser.py \
  --enable-auto-tool-choice --tool-call-parser qwen3_coder \
  --generation-config vllm --override-generation-config '{"temperature":1.0,"top_p":0.95,"top_k":-1}'
```

Changes against the model card:
- `--attention-backend TRITON_ATTN` instead of `FLASH_ATTN`: the FlashAttention build in this engine stops on GB10
  with `cudaErrorUnsupportedPtxVersion`. Only 6 of 52 layers are attention layers.
- No `--mamba-cache-mode align` (not in vLLM 0.35), no `--moe-backend flashinfer_cutlass` and no compilation config
  (engine defaults; the experts ran on FlashInfer anyway).
- No `--trust-remote-code`: transformers 5.27.1 ships `nemotron_h`, so the modeling and config code in the weights
  repository is not loaded.
- 131,072 context and 4 sequences instead of 1M and 512.

Measured: weights 58.93 GiB, KV pool 4.59 M tokens. The first start compiles FlashInfer's MoE kernel
(`fused_moe_120`), about 12 minutes with 6 parallel jobs; later starts use the cache.

## Thinking

The template default is thinking on. `chat_template_kwargs: {"enable_thinking": false}` gives an empty reasoning block;
with it, 3 of 1,005 requests in the main run showed reasoning text. The extra run sent `enable_thinking: true`.
