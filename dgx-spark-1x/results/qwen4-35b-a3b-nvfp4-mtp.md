# Qwen4-35B-A3B NVFP4 (GBNetwork) with MTP on vLLM `main` (one Spark)

Recipe: [`../recipes/qwen4-35b-a3b-nvfp4-mtp/`](../recipes/qwen4-35b-a3b-nvfp4-mtp/README.md). Numbers: [`data/qwen4-35b-a3b-nvfp4-mtp/`](data/qwen4-35b-a3b-nvfp4-mtp/).
Measured 19 December 2026 on node 2 ([hardware](../hardware.md)), directly against the engine, alone on the node.

## Conditions

- Order: one warm-up, speed three times, tool replay, then three full rounds of domain, tool hardmode, context
  pressure and short suite, then vision.
- Thinking off on every request; the replay sends `reasoning_effort` `none` or `low` instead.
- `BLOCK_CJK` off, so non-Latin characters are visible and counted.
- vLLM samples; the domain runs vary by about 3 points between repeats.

## Results

| Axis | off |
|---|---|
| Domain ¹ (27 scenarios × 3 trials, temperature 0.3), three runs | 68.5 (67.9 / 67.3 / 70.4) |
| Scenarios with non-Latin characters ¹, per run | 2 / 0 / 1 (all Chinese) |
| Tool hardmode (1 trial per run, seed 42) | 87 / 88 / 82 (mean 85.7) |
| TC-58, trial inside each hardmode call | **3 of 3 passed** |
| Context pressure 80 % of 131,072 | 97 / 100 / 100 |
| Tool-eval-bench short suite | 100 / 100 / 97 |
| Tool replay ¹, 96k-token prompt, `reasoning_effort` `none` / `low` | 8/8 / 8/8 tool calls |
| Vision ¹ (two documents, three trials) | 100 |
| Speed short / medium / long, tok/s (output tokens) | 62.2 / 67.3 / 73.7 (35 / 309 / 95) |
| 4 parallel: decode per stream / sum / total throughput | 57.4 / 233.0 / 124.5 tok/s |
| First token, 60,098-character prompt, cold / cached | 1.73 / 0.33 s |
| MTP, 2 draft tokens: accepted tokens per step | 1.91 |
| KV pool (memory share 0.70) | 2.92 M tokens |

¹ Internal scenarios, not published ([why](../../methodology.md#what-stays-internal-and-why)).

## Notes

- **Speed:** close to the 71.5–73.8 tok/s the recipe reports for a single prose stream (its own script with 500 output
  tokens, its default image). Below our current model for fast requests (97–126 tok/s).
- **Domain loss, two visible causes.** In the domain's tool scenarios the model asks for missing details instead of
  calling the tool. And it writes Chinese characters into German answers. The checkpoint's calibration data contain no
  German; its model card reports the same effect for Malay without the filter.
- **Not separated:** the FP8 run used another engine build (8 December). Whether the loss comes from the quantization
  or from the newer engine was not measured; a cross-run of NVFP4 on the older image would have left too little free disk on the node.
  Speculative decoding verifies every draft token and does not change the output.
- **Sampling:** temperature 0.3 as for every candidate; vLLM adds `top_p` 0.95 and `top_k` 20 from the checkpoint. The
  model card recommends other values without thinking ([recipe](../recipes/qwen4-35b-a3b-nvfp4-mtp/README.md#sampling)).
- **Not measured:** thinking, grounding, context beyond 128k, long sustained load.
