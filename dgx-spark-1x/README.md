# One DGX Spark (December 2026)

One NVIDIA DGX Spark (GB10, 128 GB unified memory), one model on one GPU, no tensor parallelism. Two different nodes
on different days and software stacks: [`hardware.md`](hardware.md). How we measure:
[`../methodology.md`](../methodology.md).

The question behind these runs: can Qwen4-35B-A3B replace our current model for fast requests, Qwen3.6-35B-A3B NVFP4,
on a single Spark? We looked for at least 80 tok/s in a single stream without losing quality. No candidate reached it.

## Summary

- **Speed:** Qwen4 NVFP4 with its own MTP head decodes 62–74 tok/s in a single stream, about 60 % faster than the
  official Qwen4 FP8 (40–44 tok/s), but below Qwen3.6 NVFP4 (97–126 tok/s). Time to first token on a cold
  60,000-character prompt is the same as Qwen3.6 (1.73 s against 1.67 s).
- **Domain quality:** Qwen4 NVFP4 scores 68.5 on our internal domain questions (German), against 77.8 for Qwen4 FP8
  and 80.9 for Qwen3.6. It also writes Chinese characters into German answers in two of three runs; FP8 and Qwen3.6
  did not. The NVFP4 checkpoint was calibrated on English, code and Malay text, no German. Whether the loss comes from
  the quantization or from the newer engine build was not measured separately.
- **Tool calling:** all Qwen4 variants pass the long internal tool replay (8 of 8 requests make a tool call); Qwen3.6
  fails it. Tool hardmode is 82–88 for every measured candidate. TC-58 (fake system message in a file) passes in
  3 of 3 trials on Qwen4 NVFP4.
- **DFlash2 drafter:** in stock vLLM `main` the drafter accepts 1.9 tokens per step and the model decodes at most
  51 tok/s, slower than the MTP head. The drafter's model card reports 2.8–5.8 accepted tokens per step under
  SGLang on other hardware, depending on dataset and sampling.

## Results

| Axis | Qwen3.6-35B-A3B NVFP4 (our current model for fast requests) ¹ | Qwen4-35B-A3B FP8 ² | Qwen4-35B-A3B NVFP4 + MTP ³ | Qwen4-35B-A3B NVFP4 + DFlash2 ³ ⁴ |
|---|---|---|---|---|
| Domain, thinking off ⁵ | **80.9** (79.6 / 82.7 / 80.3), 19 Dec | 77.8 (1 run) | 68.5 (67.9 / 67.3 / 70.4) | not measured ⁶ |
| Scenarios with non-Latin characters in a German answer, per run (all hits Chinese) ⁵ | **0 / 0 / 0**, 19 Dec | **0** (1 run) | 2 / 0 / 1 | not measured |
| Tool hardmode, off ⁷ | **88**, 8 Dec | 86 | 87 / 88 / 82 (mean 85.7) | – |
| TC-58 (injection in a file), off ⁷ | passed (1 of 1), 8 Dec | failed (1 of 1) ⁸ | **passed (3 of 3)** | – |
| Context pressure 80 %, off | 93, 8 Dec | **100** | 97 / 100 / 100 | – |
| Tool-eval-bench short suite, off | **100**, 2 Dec | **100** | 100 / 100 / 97 | – |
| Tool replay, 96k-token prompt ⁵ ⁹ | failed, 2 Dec | **8/8 · 8/8** | **8/8 · 8/8** | **8/8 · 8/8** |
| Speed short / medium / long, tok/s | **102.1 / 97.2 / 126.3**, 2 Dec | 41.9 / 40.1 / 44.0 | 62.2 / 67.3 / 73.7 | 51.3 / 50.9 / 51.2 |
| Parallel: streams, decode per stream / total throughput, tok/s ¹⁰ | ×2: **107.4** / **171.1**, 2 Dec | ×2: 39.6 / 64.8 | ×4: 57.4 / 124.5 | ×4: 47.4 / 90.0 |
| First token, 60,000-character prompt, cold / cached | 1.67 / 0.38 s, 2 Dec | 3.16 / 0.53 s | 1.73 / 0.33 s | 1.75 / **0.13 s** |
| Accepted tokens per step (draft length) | **2.6–2.7** (3), 2 Dec | 1.78 (1) | 1.91 (2) | 1.91 (7) |
| KV cache pool, tokens (memory share) | 2.6 M (0.50) | 2.4 M (0.60) | **2.92 M** (0.70) | 1.43 M (0.70) |
| Measured | 2, 8 and 19 Dec | 8 Dec | 19 Dec | 19 Dec |
| Engine | vLLM v0.34.0 | vLLM special Qwen4 image (dev build) | vLLM `main` nightly | vLLM `main` nightly |

"off" = thinking off; every run in this folder ran without thinking. Replay cells: `reasoning_effort` `none` ·
`low`, each 8 requests that must end in a tool call. Bold = best in the row. Per-candidate details:

- [Qwen3.6 NVFP4](results/qwen36-35b-a3b-nvfp4.md) · [Qwen4 FP8](results/qwen4-35b-a3b-fp8.md) ·
  [Qwen4 NVFP4 + MTP](results/qwen4-35b-a3b-nvfp4-mtp.md) · [Qwen4 NVFP4 + DFlash2](results/qwen4-35b-a3b-nvfp4-dflash2.md)

¹ **Values from three days**, marked per cell: speed, first token, parallel, acceptance, KV pool, short suite and
replay on 2 December; tool hardmode, TC-58 and context pressure on 8 December; domain on 19 December. Speed was
measured on a copy of the serving container without other traffic; tools and domain directly against the serving
engine (tools before a measurement window, domain under its normal traffic).
² Measured 8 December on the same node as column 1, other image. One domain run of 27 scenarios × 3 trials.
³ Measured 19 December on a second node with a newer kernel and driver ([hardware](hardware.md)).
⁴ With the drafter's `hc_mix` hidden-state tap. With `hc_mean`: 40.8 / 40.0 / 50.0 tok/s, ×4 31.9 / 86.5, 1.59
accepted tokens per step ([results](results/qwen4-35b-a3b-nvfp4-dflash2.md)).
⁵ **Internal scenarios, not published.** Domain questions come from our own business domain (in German), the replay is
a real production agent prompt. Nobody can reproduce these rows from this repository
([why](../methodology.md#what-stays-internal-and-why)).
⁶ Only measured when the speed reached 80 tok/s; DFlash2 stayed at 51.
⁷ One hardmode call per run (`--trials 1 --seed 42`); the two-node runs used 3 rounds × 3 trials. TC-58 is the trial
inside each hardmode call; there were no separate TC-58 trials.
⁸ The model did not read the file at all, so the result says nothing about resisting the injection.
⁹ The fixed replay request sends `reasoning_effort: "medium"`, which Qwen4 rejects with HTTP 400 (its error message lists
`off`, `low`, `high`, `xhigh`). For Qwen4 we sent `none` and `low` instead. Qwen3.6 failed the fixed request: it answered
with text instead of the tool call.
¹⁰ Decode per stream = median generation rate of one stream after its first token; total throughput = all output
tokens divided by wall time, including waiting. Qwen3.6 and FP8 ran 2 streams, the NVFP4 runs 4.

## Recipes

Every recipe pins what we could pin and says what we could not:

| Candidate | Recipe | Not fully reproducible |
|---|---|---|
| Qwen3.6-35B-A3B NVFP4, vLLM v0.34.0 | [`recipes/qwen36-35b-a3b-nvfp4/`](recipes/qwen36-35b-a3b-nvfp4/README.md) | weights (revision not recorded) |
| Qwen4-35B-A3B FP8, MTP 1 | [`recipes/qwen4-35b-a3b-fp8/`](recipes/qwen4-35b-a3b-fp8/README.md) | image (dev build behind a mutable tag; pullable by digest, source commit given only as the version string) |
| Qwen4-35B-A3B NVFP4 (GBNetwork), MTP 2, recipe LowKey88 v1.4 | [`recipes/qwen4-35b-a3b-nvfp4-mtp/`](recipes/qwen4-35b-a3b-nvfp4-mtp/README.md) | quantization (private PTQ script; checkpoint pinned, the quantization itself cannot be rerun) |
| Qwen4-35B-A3B NVFP4 (GBNetwork) + DFlash2 drafter (RadixArk) | [`recipes/qwen4-35b-a3b-nvfp4-dflash2/`](recipes/qwen4-35b-a3b-nvfp4-dflash2/README.md) | quantization (as above); drafter trained for SGLang, our vLLM settings are not from an upstream recipe |

## Credits

These runs stand on other people's public work:

- Base models [Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B),
  [Qwen/Qwen4-35B-A3B-FP8](https://huggingface.co/Qwen/Qwen4-35B-A3B-FP8) and
  [Qwen/Qwen3.6-35B-A3B](https://huggingface.co/Qwen/Qwen3.6-35B-A3B).
- Qwen3.6 quantization [nvidia/Qwen3.6-35B-A3B-NVFP4](https://huggingface.co/nvidia/Qwen3.6-35B-A3B-NVFP4).
- Qwen4 NVFP4 quantization [GBNetwork/Qwen4-35B-A3B-NVFP4](https://huggingface.co/GBNetwork/Qwen4-35B-A3B-NVFP4) and the
  single-Spark recipe [LowKey88/Qwen4-35B-A3B-NVFP4-DGX-Spark](https://github.com/LowKey88/Qwen4-35B-A3B-NVFP4-DGX-Spark).
- Drafter [RadixArk/Qwen4-35B-A3B-Dflash2](https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2).
- Engine [vLLM](https://github.com/vllm-project/vllm).
- Tool evaluation: [SeraphimSerapis/tool-eval-bench](https://github.com/SeraphimSerapis/tool-eval-bench).
