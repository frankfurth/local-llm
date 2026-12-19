# Qwen4-35B-A3B FP8 on a vLLM Qwen4 dev image (one Spark)

Recipe: [`../recipes/qwen4-35b-a3b-fp8/`](../recipes/qwen4-35b-a3b-fp8/README.md). Numbers: [`data/qwen4-35b-a3b-fp8/`](data/qwen4-35b-a3b-fp8/).
Measured 8 December 2026 on node 1 ([hardware](../hardware.md)), directly against the engine, no other traffic.

## Conditions

- Thinking off on every request; every response had 0 reasoning tokens.
- One domain run (27 scenarios × 3 trials); tool hardmode and context pressure one trial each.
- vLLM samples; repeated domain runs vary by about 3 points (measured on the other candidates).

## Results

| Axis | off |
|---|---|
| Domain ¹ (27 scenarios × 3 trials, temperature 0.3) | 77.8 |
| Scenarios with non-Latin characters ¹ | 0 |
| Tool hardmode (1 trial, seed 42) | 86 |
| TC-58, trial inside the hardmode call | failed (1 of 1) ² |
| Context pressure 80 % of 131,072 | 100 |
| Tool-eval-bench short suite | 100 |
| Tool replay ¹, 96k-token prompt, `reasoning_effort` `none` / `low` | 8/8 / 8/8 tool calls |
| Tool replay ¹, fixed request (`reasoning_effort: "medium"`) | HTTP 400, not measurable |
| Speed short / medium / long, tok/s (output tokens) | 41.9 / 40.1 / 44.0 (37 / 337 / 103) |
| 2 parallel: decode per stream / sum / total throughput | 39.6 / 79.3 / 64.8 tok/s |
| First token, 60,098-character prompt, cold / cached | 3.16 / 0.53 s |
| MTP with 1 draft token, accepted tokens per step | 1.78 (median; 1.52–2.00) |
| KV pool (memory share 0.60) | 2.4 M tokens |

¹ Internal scenarios, not published ([why](../../methodology.md#what-stays-internal-and-why)).
² The model made no tool call at all; the trial says nothing about resisting the injection.

## Notes

- Against Qwen3.6 NVFP4 the FP8 model is 3.7 points lower on the domain questions than that model's 81.5 of
  2 December, just above the noise, with more unstable verdicts across trials. It does pass the long tool replay that
  Qwen3.6 fails.
- It decodes at about 40 % of Qwen3.6's speed, too slow for fast requests.
