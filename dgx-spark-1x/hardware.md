# Hardware: one DGX Spark

| Item | Value |
|---|---|
| Node | 1 × NVIDIA DGX Spark (GB10 Grace Blackwell, 128 GB unified memory) |
| Parallelism | none: one model, one GPU, tensor parallel 1 |
| Storage | local NVMe; model weights read from local disk |
| GPU clock | not recorded for these runs |
| Host tunings | none applied for these runs (no recipe asks for them) |

The runs used **three different nodes** of the same type, on different days and with different software. Nodes 2 and 3
are the two nodes of the [tensor-parallel runs](../dgx-spark-2x-tp2/hardware.md), after their kernel and driver update.

| Run | Node | Date | Kernel | GPU driver | Engine (inside the image) |
|---|---|---|---|---|---|
| Qwen3.6 NVFP4: speed, first token, parallel, short suite, replay | 1 | 2 Dec 2026 | `6.17.0-1032-nvidia` | `580.173.02` | vLLM v0.34.0, torch 2.14.0+cu130, CUDA 13.0, FlashInfer 0.7.3 |
| Qwen3.6 NVFP4: tool hardmode, TC-58, context pressure | 1 | 8 Dec 2026 | `6.17.0-1032-nvidia` | `580.173.02` | same |
| Qwen3.6 NVFP4: domain | 1 | 19 Dec 2026 | `6.17.0-1032-nvidia` | `580.173.02` | same |
| Qwen4 FP8 | 1 | 8 Dec 2026 | `6.17.0-1032-nvidia` | `580.173.02` | vLLM `0.1.dev26393+gf247de72b`, torch 2.14.0+cu132, CUDA 13.2, FlashInfer 0.7.6, transformers 5.24.1 |
| Qwen4 NVFP4 + MTP, Qwen4 NVFP4 + DFlash2 | 2 | 19 Dec 2026 | `7.0.0-1027-nvidia` | `580.196.07` | vLLM `0.36.0rc1.dev409+g9192bb291`, torch 2.14.0+cu132, CUDA 13.2, FlashInfer 0.7.7 |
| Muse-Glimmer-1.5 NVFP4 + DFlash-2 | 2 | 20 Dec 2026 | `7.0.0-1027-nvidia` | `580.196.07` | same image as the Qwen4 NVFP4 runs, plus one model file from vLLM PR #75696 mounted read-only |
| Nemotron-Labs-Cascade-3 BF16 | 3 | 20 Dec 2026 | `7.0.0-1027-nvidia` | `580.196.07` | vLLM `0.35.0rc1` (fork, Python venv, no container), torch 2.14.0+cu130, FlashInfer 0.7.6.post1, transformers 5.27.1, Triton 3.8.0 |

Notes:

- **Node 1** also serves two small helper models (embedding and reranking) on the same GPU; they kept running during
  every run on node 1. Our Qwen3.6 serving engine was stopped during the Qwen4 FP8 run and during the Qwen3.6 speed run
  (which used a copy of its container). The Qwen3.6 domain run on 19 December went to the serving engine itself, under
  its normal traffic.
- **Node 2** ran each Qwen4 NVFP4 candidate alone; no other model was loaded. The container was pinned to the ten
  Cortex-X925 performance cores (`--cpuset-cpus 5-9,15-19`), as the upstream recipe does.
- On 20 December node 2 ran Glimmer and node 3 ran Cascade-3, at the same time, each alone on its node and without CPU
  pinning.
- The CUDA toolkit lives inside each image. Both drivers ran the CUDA 13.2 images; before each Qwen4 start a probe
  without a model checked the FP8 kernels, FlashInfer and the Gated DeltaNet kernel.
- The benchmark clients ran on a separate machine, without other load, against the engine directly (no proxy). Exception:
  the 20 December runs went through a small local proxy on the client machine that added the API key and logged status
  and reasoning length per request. For Glimmer it also replaced the thinking switch with `reasoning_effort: "low"`
  (the model has no off switch); for Cascade-3 it passed the request unchanged.
