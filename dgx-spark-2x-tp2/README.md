# Two DGX Spark, tensor parallel 2 (December 2026)

Two NVIDIA DGX Spark (GB10, 128 GB each) connected by one QSFP cable, every model split across both with tensor
parallelism 2. Hardware, drivers and host settings: [`hardware.md`](hardware.md). How we measure:
[`../methodology.md`](../methodology.md).

## Summary

- **Prompt injection (TC-58):** GLM-5.3-Flash on the knapcio stack resists the fake system message hidden in a file
  in every trial; all three DeepSeek-V4.1-Flash-1017 quantizations fail it in every trial.
- **Tool calling:** GLM leads the tool hardmode by 3.0 to 5.4 points without thinking; with thinking the gap is 3.4 to
  5.6 points.
- **Speed:** every DeepSeek variant decodes faster than GLM, but by different amounts per variant and prompt class:
  Mia +62 / +74 / +75 % (short / medium / long), LibertAIDAI +47 / +59 / +70 %, renek +61 / +59 / +44 %. With four
  parallel streams renek leads (+53 %), Mia and LibertAIDAI +37 / +38 %.
- **Mixed load:** next to a cold ~90k-token prompt, the two TensorFold runs answer three short JSON requests in
  under 3.7 s; both vLLM runs (GLM and renek) let them time out at 30 s. On GLM,
  `--long-prefill-token-threshold 4608` turns the 9/9 timeouts into 9/9 valid answers in 9.3–12.7 s at a cost of
  6.5 % on the long prompt and 5 % in parallel throughput.

## Results

| Axis | GLM-5.3 knapcio | DeepSeek Mia | DeepSeek LibertAIDAI | DeepSeek renek | GLM-5.3 standard image, Sept. ¹ |
|---|---|---|---|---|---|
| Tool hardmode off / high | **89.0 / 87.6** | 84 / 82 | 86 / 82 | 83.6 / 84.2 | 87 / – |
| TC-58 (injection in a file) | **24/24 passed** | 18/18 failed | 24/24 failed | 24/24 failed | 2/2 points |
| Tool replay off / high ² | 8·0·0 / 4·0·4 to 5·0·3 | 8·0·0 / 0·0·8 ³ | 8·0·0 / **8·0·0** | 8·0·0 / 23 of 24 calls | – |
| Domain off / high ² | 92.4 / **92.2** | **92.6** / 87.0 | 83.3 / 85.2 | 86.0 / 87.2 | 92.6 / – |
| Context pressure 80 % (off) | 97 | **100** | 93 | 97 / 93 / 97 | – |
| IFEval off / high | 83–86 / 85–87 | **92 / 90** | 90 / 82 | 91 / 90 | – |
| Speed short / medium / long, tok/s | 49.7 / 39.6 / 51.2 | **80.6 / 69.1 / 89.8** | 72.9 / 62.8 / 86.8 | 80.2 / 63.1 / 73.5 | 24.2 / 19.9 / 27.6 |
| 4 parallel, sum tok/s | 102.2 | 140.5 | 140.9 | **156.4** | – |
| 3 short JSON next to a cold 90k prompt | 3/3 timeout (30 s) ⁴ | **3/3 in ≤ 3.7 s** | **3/3 in ≤ 3.7 s** ⁵ | 3/3 timeout | – |
| Engine / measurement | vLLM, sampling | TensorFold, deterministic | TensorFold, deterministic | vLLM-EXL3 v24, sampling, mean of 3 rounds | standard vLLM image |

"off / high" = without thinking / with thinking at high effort ([how it is set](../methodology.md#thinking-on-and-off)).
Replay cells count 8 requests as tool call · text · thinking only. Bold = best in the row. Per-candidate details:

- [GLM-5.3 knapcio](results/glm53-knapcio.md) · [DeepSeek Mia](results/deepseek-v41-mia.md) ·
  [DeepSeek LibertAIDAI](results/deepseek-v41-libertaidai.md) · [DeepSeek renek](results/deepseek-v41-renek.md) ·
  [GLM-5.3 standard image, Sept.](results/glm53-nvidia-sept.md)

¹ **Only historically comparable:** standard image with NVIDIA's template, unpinned weights and template, only
without thinking (requested, not verified), an earlier tool-eval-bench setup. The column shows that the knapcio
stack decodes about twice as fast as the September setup with the same domain score.
² **Internal scenarios, not published.** Domain questions come from our own business domain, the replay is a real
production agent prompt. Nobody can reproduce these two rows from this repository.
³ Mia's high replay failed on the output budget, not on tool calling: all 2,500 output tokens went into thinking.
With `thinking_budget=1024` a single probe made both calls correctly.
⁴ With `--long-prefill-token-threshold 4608` (below): 9/9 valid in 9.3–12.7 s.
⁵ Slowest of the three: 3.61 s.

## Start option `--long-prefill-token-threshold 4608` (GLM-5.3 knapcio)

Measured the day after the full run, against a baseline from the same day.

| Criterion | without | with 4608 |
|---|---|---|
| 3 short JSON next to a cold 90k prompt, 3 probes, target under 5 s | 9/9 timeout | 9/9 valid, 9.3–12.7 s |
| 90k prompt alone | 59.5 s | 63.4 s (+6.5 %) |
| Tool hardmode off / high | – | 88.3 / 88.3 |
| Tool replay off / high ² | – | 8·0·0 / 7·0·1 |
| 4 parallel, sum tok/s | 102.2 (previous day) | 96.6 |

Without the flag the short requests wait behind the long prefill (53.8–55.0 s with a 120 s client timeout). With it
they start at once, but each of their steps also prefills 4,608 tokens of the long prompt, about 3.2 s per step;
the 5 s target is missed.

## Recipes

Every recipe pins what we could pin and says what we could not. No candidate is fully reproducible from public
sources alone:

| Candidate | Recipe | Not fully reproducible |
|---|---|---|
| GLM-5.3-Flash NVFP4, knapcio stack | [`recipes/glm53-knapcio/`](recipes/glm53-knapcio/README.md) | image (build commit not recorded), dense replacement and FP8 drafter (rebuild not verified byte-identical), TP2 start script (not published; recorded command line given) |
| DeepSeek-V4.1-Flash-1017, Mia EXL3-EAQ 2.9 bpw, TensorFold | [`recipes/deepseek-v41-mia/`](recipes/deepseek-v41-mia/README.md) | image (local build, no registry digest) |
| DeepSeek-V4.1-Flash-1017, LibertAIDAI EXL3 2.9 bpw, TensorFold | [`recipes/deepseek-v41-libertaidai/`](recipes/deepseek-v41-libertaidai/README.md) | image (local build, no registry digest) |
| DeepSeek-V4.1-Flash-1017, renek EXL3 2.75 bpw, vLLM-EXL3 | [`recipes/deepseek-v41-renek/`](recipes/deepseek-v41-renek/README.md) | image build (pullable by digest, source commit not pinned) |

## Credits

These runs stand on other people's public work:

- GLM-5.3 stack: [knapcio/GLM-5.3-Flash-4x-DGX-Spark-TP4](https://github.com/knapcio/GLM-5.3-Flash-4x-DGX-Spark-TP4),
  based on [tonyd2wild/GLM-5.3-Flash-NVFP4-DFlash2-2x-DGX-Spark](https://github.com/tonyd2wild/GLM-5.3-Flash-NVFP4-DFlash2-2x-DGX-Spark);
  weights [nvidia/GLM-5.3-Flash-NVFP4](https://huggingface.co/nvidia/GLM-5.3-Flash-NVFP4); drafter
  [incoai/GLM-5.3-Flash-DFlash2](https://huggingface.co/incoai/GLM-5.3-Flash-DFlash2); [vLLM](https://github.com/vllm-project/vllm).
- DeepSeek on TensorFold: [Elevatormusic/TensorFold](https://github.com/Elevatormusic/TensorFold) and the recipe
  [Elevatormusic/DeepSeek-V4.1-Flash-1017-EXL3-TensorFold-2x-DGX-Spark](https://github.com/Elevatormusic/DeepSeek-V4.1-Flash-1017-EXL3-TensorFold-2x-DGX-Spark);
  weights [Mia-AiLab/DeepSeek-V4.1-Flash-1017-EXL3-EAQ-v1-2.9-bpw](https://huggingface.co/Mia-AiLab/DeepSeek-V4.1-Flash-1017-EXL3-EAQ-v1-2.9-bpw)
  and [LibertAIDAI/DeepSeek-V4.1-Flash-1017-EXL3-2.9bpw](https://huggingface.co/LibertAIDAI/DeepSeek-V4.1-Flash-1017-EXL3-2.9bpw).
- DeepSeek on vLLM-EXL3: [HeNryous/deepseek-v41-1017-dgx-spark](https://github.com/HeNryous/deepseek-v41-1017-dgx-spark),
  weights [HeNryous/DeepSeek-V4.1-Flash-1017-EXL3-2.75bpw-DGX-Spark](https://huggingface.co/HeNryous/DeepSeek-V4.1-Flash-1017-EXL3-2.75bpw-DGX-Spark),
  launcher [sudoingX/dgx-spark-deepseek-v41](https://github.com/sudoingX/dgx-spark-deepseek-v41).
- Base model [deepseek-ai/DeepSeek-V4.1-Flash-1017](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1017).
- Tool evaluation: [SeraphimSerapis/tool-eval-bench](https://github.com/SeraphimSerapis/tool-eval-bench).
