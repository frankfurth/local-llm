# Recipe: Qwen3.6-35B-A3B NVFP4 on vLLM v0.34.0 (one Spark)

Results: [`../../results/qwen36-35b-a3b-nvfp4.md`](../../results/qwen36-35b-a3b-nvfp4.md). Hardware: [`../../hardware.md`](../../hardware.md) (node 1).
This is our current model for fast requests; it serves as the reference for the Qwen4 candidates.

## Components

| Component | Pin | Public source |
|---|---|---|
| Image | `vllm/vllm-openai:v0.34.0`, pulled by digest `sha256:20fdb089454afbb324efa4110a2c025ff7b27cc1a086e07aa580b18df8ad1ce1` (vLLM 0.34.0, torch 2.14.0+cu130, CUDA 13.0, transformers 5.22.2, FlashInfer 0.7.3) | Docker Hub |
| Weights | `nvidia/Qwen3.6-35B-A3B-NVFP4`; revision not recorded | Hugging Face |
| Chat template | the one shipped with the weights | Hugging Face |
| Recipe | our own configuration, no upstream recipe | this file |

**Not fully reproducible:**
- **weights**: we did not record the revision we downloaded. The repository's last change on Hugging Face is from
  29 August 2026, before all runs here, but we have not compared our copy with it.

## Start

```bash
docker run -d --restart no --gpus all --ipc host --shm-size 16g --ulimit memlock=-1 \
  -p 8000:8000 -v <MODEL_DIR>:/models/nv35b:ro \
  -e VLLM_ALLOW_LONG_MAX_MODEL_LEN=1 -e TORCH_CUDA_ARCH_LIST=12.1a \
  -e PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True -e TORCH_MATMUL_PRECISION=high \
  -e NVIDIA_FORWARD_COMPAT=1 -e NVIDIA_DISABLE_REQUIRE=1 -e ENABLE_NVFP4_SM100=0 \
  -e VLLM_USE_FLASHINFER_SAMPLER=1 -e VLLM_USE_FLASHINFER_MOE_FP4=0 -e FLASHINFER_DISABLE_VERSION_CHECK=1 \
  -e CUTE_DSL_ARCH=sm_121a \
  --entrypoint vllm vllm/vllm-openai@sha256:20fdb089454afbb324efa4110a2c025ff7b27cc1a086e07aa580b18df8ad1ce1 \
  serve /models/nv35b --served-model-name qwen36-35b-a3b --host 0.0.0.0 --port 8000 --api-key "$API_KEY" \
  --tensor-parallel-size 1 --trust-remote-code --dtype auto --quantization modelopt --kv-cache-dtype fp8 \
  --attention-backend flashinfer --moe-backend marlin --gpu-memory-utilization 0.50 --max-model-len 262144 \
  --max-num-seqs 64 --max-num-batched-tokens 8192 --enable-chunked-prefill --async-scheduling \
  --enable-prefix-caching --enable-auto-tool-choice --tool-call-parser qwen3_coder --reasoning-parser qwen3 \
  --speculative-config '{"method":"mtp","num_speculative_tokens":3,"moe_backend":"triton"}' \
  --default-chat-template-kwargs '{"enable_thinking":false}' \
  --override-generation-config '{"temperature":0.7,"top_p":0.8,"top_k":20}'
```

- `<MODEL_DIR>` holds the weights. Our container passed the key through vLLM's environment variable instead of
  `--api-key`, so it does not show up in `ps`; both make `/v1/*` require the key.
- `VLLM_USE_FLASHINFER_MOE_FP4` is not a variable vLLM 0.34.0 knows; it has no effect and is kept as recorded.
- The memory share 0.50 leaves room for the two helper models on the same node. vLLM 0.34.0 sizes the KV pool from the
  free memory after warm-up, with 0.50 as the ceiling; the pool varied between starts (2.6 to 3.1 M tokens).
- Measured: MTP with 3 draft tokens accepts 2.6–2.7 tokens per step.

## Thinking

All runs: thinking off. The server default is off (`--default-chat-template-kwargs`), and the clients also send
`chat_template_kwargs: {"enable_thinking": false, "thinking": false}`
([methodology](../../../methodology.md#thinking-on-and-off)). The generation-config override applies only where a
request sets no sampling values; the domain runs send temperature 0.3, the speed and tool runs temperature 0.
