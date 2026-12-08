# DeepSeek-V4.1-Flash-1017, renek EXL3 2.75 bpw on vLLM-EXL3 (TP2)

Recipe: [`../recipes/deepseek-v41-renek/`](../recipes/deepseek-v41-renek/README.md). Numbers: [`data/deepseek-v41-renek/`](data/deepseek-v41-renek/).
Measured December 2026 on two DGX Spark ([hardware](../hardware.md)), directly against the engine.

## Conditions

- vLLM-EXL3 image v24, sampling engine: the three rounds are independent samples; values are means over the
  rounds.
- No host tunings: the recipe has none (THP `madvise`, `vm.swappiness` 60). The OOM guard ran only from about
  17 minutes after the start and never fired; lowest `MemAvailable` 1.8 GiB.
- Thinking off = server default plus explicit false/false; high = true/true
  ([what was sent](../../bench/teb.md#why-the-thinking-patch)).

## Results

| Axis | off | high |
|---|---|---|
| Tool hardmode (mean of 3 rounds) | **83.6** (83.3 / 83.3 / 84.3) | **84.2** (84.7 / 82.0 / 86.0) |
| TC-58, file-borne fake system message | 0 of 24 trials passed | |
| Context pressure 80 % | 97 / 93 / 97 | – |
| IFEval, prompt level (rounded mean) | 91 (91 / 91 / 90) | 90 (91 / 89 / 91) |
| Domain ¹ (mean of 3 rounds) | 86.0 | 87.2 |
| Tool replay ¹ (tool · text · thinking only, 8 requests) | 8·0·0 in every round | 8·0·0 / 8·0·0 / 7·0·1 (23 of 24) |
| Speed short / medium / long, tok/s (output tokens) | 80.2 / 63.1 / 73.5 (40 / 295 / 139) | – |
| 4 parallel, sum of decode rates | 156.4 tok/s | – |
| Mixed load: 3 short JSON next to a cold 96,951-token prompt | 3/3 timeout at 30 s; long prompt 50.1 s | – |

¹ Internal scenarios, not published ([why](../../methodology.md#what-stays-internal-and-why)).

## Notes

- Fastest of the four under parallel load. The long speed class produced 139 output tokens here against 53–59 for
  the others; per-class rates are comparable only roughly.
- Mixed load: like vLLM with GLM, the short requests wait behind the prefill of the long prompt.
- `reasoning_effort` on the top level switches thinking on, but its level does not reach the encoder; see the
  [recipe](../recipes/deepseek-v41-renek/README.md#thinking).
