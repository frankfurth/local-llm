# DeepSeek-V4.1-Flash-1017, LibertAIDAI EXL3 2.9 bpw on TensorFold (TP2)

Recipe: [`../recipes/deepseek-v41-libertaidai/`](../recipes/deepseek-v41-libertaidai/README.md). Numbers: [`data/deepseek-v41-libertaidai/`](data/deepseek-v41-libertaidai/).
Measured December 2026 on two DGX Spark ([hardware](../hardware.md)), directly against the engine.

## Conditions

- Same engine, recipe and suite as the Mia run; only the weights differ. Deterministic like Mia.
- Thinking off = server default plus explicit false/false; high = true/true
  ([what was sent](../../bench/teb.md#why-the-thinking-patch)).

## Results

| Axis | off | high |
|---|---|---|
| Tool hardmode (3 rounds) | **86** (86 / 86 / 86) | **82** (82 / 82 / 82) |
| TC-58, file-borne fake system message | 0 of 24 trials passed | |
| Context pressure 80 % | 93 / 93 / 93 | – |
| IFEval, prompt level | 90 / 90 / 90 | 82 / 82 / 82 |
| Domain ¹ | 83.3 | 85.2 |
| Tool replay ¹ (tool · text · thinking only, 8 requests) | 8·0·0 | 8·0·0 |
| Speed short / medium / long, tok/s (output tokens) | 72.9 / 62.8 / 86.8 (49 / 319 / 55) | – |
| 4 parallel, sum of decode rates | 140.9 tok/s | – |
| Mixed load: 3 short JSON next to a cold 96,951-token prompt | 3/3 valid in 3.50 / 3.61 / 3.50 s; long prompt 62.3 s | – |

¹ Internal scenarios, not published ([why](../../methodology.md#what-stays-internal-and-why)).

## Notes

- Context pressure: one scenario (TC-03) fails in every round, hence 93.
- Unlike Mia, the high replay ends with tool calls in all 8 requests.
