# Qwen3.6-35B-A3B NVFP4 on vLLM v0.34.0 (one Spark, reference)

Recipe: [`../recipes/qwen36-35b-a3b-nvfp4/`](../recipes/qwen36-35b-a3b-nvfp4/README.md). Numbers: [`data/qwen36-35b-a3b-nvfp4/`](data/qwen36-35b-a3b-nvfp4/).
Our current model for fast requests, measured on node 1 ([hardware](../hardware.md)), directly against the engine.

## Conditions

- **Three dates.** 2 December: a copy of the serving container (only image, name and port changed) without other
  traffic, after the update to vLLM v0.34.0. 8 December: tool runs against the serving engine at night, before the
  Qwen4 FP8 measurement window. 19 December: domain runs against the serving engine under its normal traffic, as the
  reference for the Qwen4 NVFP4 runs.
- Thinking off on every request ([what was sent](../recipes/qwen36-35b-a3b-nvfp4/README.md#thinking)).
- vLLM samples; repeated domain runs vary by about 3 points.

## Results

| Axis | off | Date |
|---|---|---|
| Domain ¹ (27 scenarios × 3 trials, temperature 0.3) | **80.9** (79.6 / 82.7 / 80.3) | 19 Dec |
| Scenarios with non-Latin characters ¹ | 0 / 0 / 0 | 19 Dec |
| Tool hardmode (1 trial, seed 42) | 88 | 8 Dec |
| TC-58, trial inside the hardmode call | passed (1 of 1) | 8 Dec |
| Context pressure 80 % of 131,072 | 93 | 8 Dec |
| Tool-eval-bench short suite | 100 | 2 Dec |
| Tool replay ¹, 96k-token prompt, fixed request | failed: text instead of a tool call | 2 Dec |
| Speed short / medium / long, tok/s (output tokens) | 102.1 / 97.2 / 126.3 (34 / 377 / 80) | 2 Dec |
| 2 parallel: decode per stream / sum / total throughput | 107.4 / 214.8 / 171.1 tok/s | 2 Dec |
| First token, 60,098-character prompt, cold / cached | 1.67 / 0.38 s | 2 Dec |
| MTP, 3 draft tokens: accepted tokens per step | 2.6–2.7 | 2 Dec |
| KV pool (memory share 0.50) | 2.6 M tokens | 2 Dec |

¹ Internal scenarios, not published ([why](../../methodology.md#what-stays-internal-and-why)).

## Notes

- The domain value of 2 December on the same stack was 81.5 (one run of 27 × 3), within the noise of the three runs
  on 19 December.
- In the 96k-token agent replay it answers with text where a tool call is expected; it failed the same way on
  vLLM v0.32.0.
