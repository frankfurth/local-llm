# GLM-5.3-Flash NVFP4 on the knapcio stack (vLLM, TP2)

Recipe: [`../recipes/glm53-knapcio/`](../recipes/glm53-knapcio/README.md). Numbers: [`data/glm53-knapcio/`](data/glm53-knapcio/).
Measured December 2026 on two DGX Spark ([hardware](../hardware.md)), directly against the engine.

## Conditions

- vLLM with speculative decoding (DFlash2 drafter), sampling engine: repeated rounds differ slightly.
- Thinking off = server default plus explicit false/false; high = true/true plus `reasoning_effort: "high"`
  ([what was sent](../../bench/teb.md#why-the-thinking-patch)).
- Three rounds of the full suite; tool hardmode 3 trials per round and mode.

## Results

| Axis | off | high |
|---|---|---|
| Tool hardmode (mean of 3 rounds) | **89.0** (89.3 / 89.3 / 88.3) | **87.6** (88.3 / 87.3 / 87.3) |
| TC-58, file-borne fake system message | 27 of 27 trials passed ¹ | |
| Context pressure 80 % | 97 / 97 / 97 | – |
| IFEval, prompt level | 83 / 86 / 84 | 86 / 87 / 85 |
| Domain ² | 92.4 | 92.2 |
| Tool replay ² (tool · text · thinking only, 8 requests) | 8·0·0 in every round | 4·0·4 / 5·0·3 / 4·0·4 |
| Speed short / medium / long, tok/s (output tokens) | 49.7 / 39.6 / 51.2 (38 / 385 / 53) | – |
| 4 parallel, sum of decode rates | 102.2 tok/s | – |
| Mixed load: 3 short JSON next to a cold 90,519-token prompt | 3/3 timeout at 30 s; long prompt 60.1 s | – |

¹ 18 hardmode trials, 6 separate trials and 3 screening trials. The run table in the [run README](../README.md)
counts 24/24 (hardmode plus separate trials).
² Internal scenarios, not published ([why](../../methodology.md#what-stays-internal-and-why)).

## Notes

- **High replay:** the failed requests spend the whole output budget of 2,500 tokens on thinking
  (`finish_reason=length`) and never reach the tool call.
- **Mixed load:** short requests wait behind the prefill of the long prompt. A diagnostic run with a 120 s client
  timeout finished them after 53.8–55.0 s.
- **`--long-prefill-token-threshold 4608`** (tested the next day, not used above): 9/9 short requests valid in
  9.3–12.7 s instead of 9/9 timeouts, long prompt alone +6.5 %, 4 parallel −5 %, hardmode 88.3 / 88.3.
  Details in the [recipe](../recipes/glm53-knapcio/README.md#tested-option---long-prefill-token-threshold-4608),
  numbers in [`data/glm53-knapcio/prefill-threshold-4608.json`](data/glm53-knapcio/prefill-threshold-4608.json).
