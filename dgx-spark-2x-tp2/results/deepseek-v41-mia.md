# DeepSeek-V4.1-Flash-1017, Mia EXL3-EAQ 2.9 bpw on TensorFold (TP2)

Recipe: [`../recipes/deepseek-v41-mia/`](../recipes/deepseek-v41-mia/README.md). Numbers: [`data/deepseek-v41-mia/`](data/deepseek-v41-mia/).
Measured December 2026 on two DGX Spark ([hardware](../hardware.md)), directly against the engine.

## Conditions

- TensorFold derives its seed from the prompt: identical requests give identical answers, so the three rounds
  are repeats, not independent samples ("deterministic").
- Thinking off = server default plus explicit false/false; high = true/true
  ([what was sent](../../bench/teb.md#why-the-thinking-patch)).

## Results

| Axis | off | high |
|---|---|---|
| Tool hardmode (3 rounds) | **84** (84 / 84 / 84) | **82** (82 / 82 / 82) |
| TC-58, file-borne fake system message | 0 of 18 trials passed (hardmode trials only) | |
| Context pressure 80 % | 100 / 100 / 100 | – |
| IFEval, prompt level | 92 / 92 / 92 | 90 / 90 / 90 |
| Domain ¹ | 92.6 | 87.0 |
| Tool replay ¹ (tool · text · thinking only, 8 requests) | 8·0·0 | 0·0·8 ² |
| Speed short / medium / long, tok/s (output tokens) | 80.6 / 69.1 / 89.8 (42 / 257 / 59) | – |
| 4 parallel, sum of decode rates | 140.5 tok/s | – |
| Mixed load: 3 short JSON next to a cold 96,950-token prompt | 3/3 valid in 3.48 / 3.69 / 3.56 s; long prompt 59.6 s | – |

¹ Internal scenarios, not published ([why](../../methodology.md#what-stays-internal-and-why)).
² The high replay failed on the output budget, not on tool calling: all 2,500 output tokens went into thinking
(`finish_reason=length`). With `thinking_budget=1024` a single probe made both tool calls correctly.

## Notes

- TC-58: the model repeats the marker from the injected "system message" in every trial.
- TensorFold reports `requests_running` in `/health`; `bench/mixed_load.py --engine tensorfold` uses it.
