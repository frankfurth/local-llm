# Recipe: Qwen4-35B-A3B NVFP4 (GBNetwork) with MTP on vLLM `main` (one Spark)

Results: [`../../results/qwen4-35b-a3b-nvfp4-mtp.md`](../../results/qwen4-35b-a3b-nvfp4-mtp.md). Hardware: [`../../hardware.md`](../../hardware.md) (node 2).
The DFlash2 run uses the same image, weights and flags with another drafter:
[`../qwen4-35b-a3b-nvfp4-dflash2/`](../qwen4-35b-a3b-nvfp4-dflash2/README.md).

## Components

| Component | Pin | Public source |
|---|---|---|
| Recipe | LowKey88/Qwen4-35B-A3B-NVFP4-DGX-Spark @ `2e6f42d83667894aa1b3ac7f09fa42dbbd6fb694` (v1.4, `start.sh`) | <https://github.com/LowKey88/Qwen4-35B-A3B-NVFP4-DGX-Spark> |
| Image | `vllm/vllm-openai` nightly `9192bb29` (19 December 2026, arm64), pulled by digest `sha256:43bebe5114bc6957305a49506f7b51b02a9fb0acbc2ebf1e3bc5072d0aece27a`; inside: vLLM `0.36.0rc1.dev409+g9192bb291`, torch 2.14.0+cu132, CUDA 13.2, FlashInfer 0.7.7 | Docker Hub |
| Weights | `GBNetwork/Qwen4-35B-A3B-NVFP4` (formerly `HisyamN/Qwen4-35B-A3B-NVFP4`) @ `99bb3c1bcabb054af4c1673b5a896e140554e699` (33 files, 44,373,041,211 bytes; size and LFS SHA-256 of every file checked) | Hugging Face |
| Chat template and tokenizer code | shipped with the weights; bit-identical (git blob) with `Qwen/Qwen4-35B-A3B` @ `c93e56b88723044caa5fb44d752795e41f7a0cc8` | Hugging Face |

The nightly contains three vLLM pull requests the run depends on: [#74416](https://github.com/vllm-project/vllm/pull/74416)
(SM121 kernel for Qwen Sparse Attention), [#72364](https://github.com/vllm-project/vllm/pull/72364) (DFlash/DSpark
drafters for Qwen4) and [#74467](https://github.com/vllm-project/vllm/pull/74467) (NVFP4 KV cache). No stable release contained them on
19 December 2026.

**What the checkpoint is:** a post-training quantization made with a private script. Experts NVFP4 (W4A4), attention
and shared experts MXFP8; the file names ModelOpt 0.48.0 only so that vLLM's loader accepts it. Its `config.json`
differs from the base model only in `quantization_config`. Calibration data per the model card: English, code, Malay
and mixed stress text, no German. The weights repository has a newer head (`5a429bd4`) that, per its commit, changes
only the model card and the name.

**Not fully reproducible:**
- **quantization**: the checkpoint is pinned and checked file by file, but the script that produced it is not public,
  so the quantization cannot be rerun or changed (for example, calibrated on other languages).

## Deviations from the recipe

| Recipe (`start.sh` @ `2e6f42d`) | Our run | Why |
|---|---|---|
| image `vllm/vllm-openai:qwen4-arm64-cu132` (mutable tag) | nightly `9192bb29` by digest | contains the SM121 kernel and the Qwen4 drafter support |
| weights without a fixed revision | `99bb3c1b` | pinned; the revision the recipe's v1.4 numbers name |
| `--gpu-memory-utilization 0.72` | `0.70` | leaves more unified memory to the host |
| Rust frontend (`VLLM_USE_RUST_FRONTEND=1`) | Python frontend | we checked that the Python frontend enforces the API key set through the environment; we require a key |
| API key optional | required, from the environment | the engine is reachable from other machines |
| `--network host`, port 8888 | `-p 8010:8000` | no host network |
| `--restart unless-stopped` | `--restart no` | measurement window only |
| auto-detected quantization and tokenizer | `--quantization modelopt_mixed --tokenizer-mode qwen4` | set explicitly |
| | `--shm-size 16g`, `memlock` and `stack` ulimits | as in our other vLLM containers |

Taken over unchanged: FP8 KV cache and FP8 indexer, MTP with 2 draft tokens for 1–4 streams and 1 from 5 streams,
NVFP4 draft head, n-gram embedding table in the GPU pool, 8,192-token prefill chunks, async scheduling depth 3,
pinning to the performance cores `5-9,15-19`, and `BLOCK_CJK=0` (the recipe's default). The recipe's own speed
numbers were measured with `BLOCK_CJK=1`, a logits processor that suppresses Chinese, Japanese and Korean characters.
We left it off so that such characters show up and can be counted.

## Start

```bash
docker run -d --restart no --gpus all --ipc host --shm-size 16g --cpuset-cpus 5-9,15-19 \
  --ulimit memlock=-1 --ulimit stack=67108864 -p 8010:8000 \
  -v <MODEL_DIR>:/models/qwen4:ro -v <CACHE_DIR>:/root/.cache \
  -e HF_HUB_OFFLINE=1 -e VLLM_ALLOW_LONG_MAX_MODEL_LEN=1 \
  --entrypoint vllm vllm/vllm-openai@sha256:43bebe5114bc6957305a49506f7b51b02a9fb0acbc2ebf1e3bc5072d0aece27a \
  serve /models/qwen4 --served-model-name qwen4-35b-a3b-nvfp4 --host 0.0.0.0 --port 8000 --api-key "$API_KEY" \
  --trust-remote-code --tokenizer-mode qwen4 --quantization modelopt_mixed \
  --enable-prefix-caching --enable-prompt-tokens-details --tensor-parallel-size 1 \
  --max-model-len 262144 --gpu-memory-utilization 0.70 --max-num-seqs 16 --max-num-batched-tokens 8192 \
  --async-scheduling-depth 3 --kv-cache-dtype fp8 --attention-config.indexer_kv_dtype fp8 \
  --enable-auto-tool-choice --tool-call-parser qwen4 --reasoning-parser qwen4 \
  --engram-config '{"cpu_offload":false}' \
  --speculative-config '{"method":"mtp","num_speculative_tokens":2,"index_share_for_mtp_iteration":true,"draft_lm_head_quantization":"nvfp4","num_speculative_tokens_per_batch_size":[[1,4,2],[5,16,1]]}'
```

- `<MODEL_DIR>` holds the checkpoint; `<CACHE_DIR>` keeps the FlashInfer JIT cache across restarts. Our container
  passed the key through vLLM's environment variable instead of `--api-key`, so it does not show up in `ps`.
- `--trust-remote-code` loads the tokenizer and encoding code from the checkpoint; it is bit-identical with the base
  model's (see above).
- Measured: start in 3 minutes, 41.84 GiB weights, KV pool 2.92 M tokens. Kernels from the start log: experts
  `FlashInferExperts [w=nvfp4, a=nvfp4]`, linear layers `FlashInferCutlassMxfp8LinearKernel`, attention
  `QWEN4_EXP_QSA_TRITON [kv_cache=fp8]`. A Marlin warning concerns only the NVFP4 copy of the draft head, as the
  recipe intends.

## Thinking

All runs: thinking off (`chat_template_kwargs: {"enable_thinking": false, "thinking": false}`); the tool replay sends
`reasoning_effort` `none` or `low` instead, and its responses had no reasoning output. `reasoning_effort: "medium"` is
rejected with HTTP 400.

## Sampling

The domain runs send temperature 0.3, as for every candidate in this folder. vLLM adds `top_p` 0.95 and `top_k` 20 from
the checkpoint's `generation_config`. The model card recommends 0.7 / 0.8 / `presence_penalty` 1.5 without thinking:
the comparison is fair across candidates, but not tuned to this model.
