# Recipe: Qwen4-35B-A3B FP8 on a vLLM Qwen4 dev image (one Spark)

Results: [`../../results/qwen4-35b-a3b-fp8.md`](../../results/qwen4-35b-a3b-fp8.md). Hardware: [`../../hardware.md`](../../hardware.md) (node 1).

## Components

| Component | Pin | Public source |
|---|---|---|
| Image | `vllm/vllm-openai:qwen4` (special Qwen4 image, published 3 December 2026), pulled by digest `sha256:63a160daa7b2c7eac713d2097c6d84d52d4ccf9a935788acdd610a563d39d286`; inside: vLLM `0.1.dev26393+gf247de72b`, torch 2.14.0+cu132, CUDA 13.2, FlashInfer 0.7.6, transformers 5.24.1 | Docker Hub |
| Weights | `Qwen/Qwen4-35B-A3B-FP8` @ `aeea6b313e3ce2b4df043194bcb0aa3a5a25ec9c` (33 shards, 57 GB) | Hugging Face |
| Chat template and tokenizer code | shipped with the weights (`--trust-remote-code`) | Hugging Face |
| Recipe | our own configuration; no upstream single-Spark recipe | this file |

**Not fully reproducible:**
- **image**: a development build behind a mutable tag. It is pullable by the digest above; the source commit is only
  visible as the version string (`gf247de72b`), we did not verify it against a vLLM commit.

The weights repository has a newer head (`96ea0a85`, 8 December, "Update MTP weights and model card"); our run used
the revision above.

## Start

```bash
docker run -d --restart no --gpus all --ipc host --shm-size 16g --ulimit memlock=-1 --ulimit stack=67108864 \
  -p 8010:8000 -v <MODEL_DIR>:/models/qwen4:ro -e HF_HUB_OFFLINE=1 \
  -e VLLM_ALLOW_LONG_MAX_MODEL_LEN=1 \
  --entrypoint vllm vllm/vllm-openai@sha256:63a160daa7b2c7eac713d2097c6d84d52d4ccf9a935788acdd610a563d39d286 \
  serve /models/qwen4 --served-model-name qwen4-35b-a3b-fp8 --host 0.0.0.0 --port 8000 --api-key "$API_KEY" \
  --trust-remote-code --enable-prefix-caching --tensor-parallel-size 1 --max-model-len 262144 \
  --gpu-memory-utilization 0.60 --max-num-seqs 16 --disable-flashinfer-autotune --kv-cache-dtype fp8 \
  --enable-auto-tool-choice --tool-call-parser qwen4 --reasoning-parser qwen4 \
  --speculative-config '{"method":"mtp","num_speculative_tokens":1,"index_share_for_mtp_iteration":true}' \
  --engram-config '{"disk_offload":true}'
```

- `<MODEL_DIR>` holds the weights. `/v1/*` without a key answers 401. Our container passed the key through vLLM's
  environment variable instead of `--api-key`, so it does not show up in `ps`.
- `--engram-config '{"disk_offload":true}'` keeps the model's n-gram embedding table on the SSD instead of in the GPU
  pool; the memory share 0.60 leaves room for two helper models on the same node.
- Measured: start in 2.5 minutes, 37.4 GiB weights, 30 Gated DeltaNet and 10 Qwen Sparse Attention layers (Triton,
  FP8 KV), KV pool 2.4 M tokens, MTP with 1 draft token accepts 1.78 tokens per step (median; 1.52–2.00).
- Make sure the container is gone (`docker rm -f`) before another engine starts on the node. In our run a second
  engine started while this one was still loaded and ran out of memory.

## Thinking

All runs: thinking off. The Qwen4 template maps `enable_thinking: false` to "reasoning effort off" with an empty thinking
block (checked offline on the tokenizer); every response had 0 reasoning tokens. `reasoning_effort: "medium"` is
rejected with HTTP 400.
