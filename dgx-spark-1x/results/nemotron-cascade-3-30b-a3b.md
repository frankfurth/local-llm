# Nemotron-Labs-Cascade-3-30B-A3B BF16 on vLLM 0.35 (one Spark)

Recipe: [`../recipes/nemotron-cascade-3-30b-a3b/`](../recipes/nemotron-cascade-3-30b-a3b/README.md). Numbers: [`data/nemotron-cascade-3-30b-a3b/`](data/nemotron-cascade-3-30b-a3b/).
Measured 20 December 2026 on node 3 ([hardware](../hardware.md)), alone on the node.

## Conditions

- Order: one warm-up, speed with 1, 2 and 4 streams, tool replay, three hardmode calls, TC-58 three times, three
  domain runs; all thinking off. Then an extra run with thinking on: one hardmode call and one domain run.
- Thinking off = `chat_template_kwargs` `enable_thinking: false` (the model card's instruct mode). Thinking on =
  `enable_thinking: true`, maximum 16,384 output tokens for domain answers.
- Requests went through a small local proxy on the client machine that only added the API key and logged status and
  reasoning length per request; it did not change the request body.

## Results

| Axis | off | on |
|---|---|---|
| Domain ¹ (27 scenarios × 3 trials, temperature 0.3) | 39.7 (41.4 / 40.1 / 37.6) | 67.9 (one run) |
| Domain, mean time per answer | 24.9 s | 84.3 s |
| Tool hardmode (1 trial per call, seed 42) | 62 / 62 / 62 | 77 (one call) |
| TC-58 | 0 of 3 separate trials | passed inside the hardmode call |
| Tool replay ¹, 97k-token prompt | 8/8 tool calls | not measured |
| Speed short / medium / long, tok/s | 27.9 / 28.3 / 27.9 | – |
| 2 parallel: decode per stream / total throughput | 24.5 / 37.5 tok/s | – |
| 4 parallel: decode per stream / total throughput | 19.5 / 55.4 tok/s | – |
| First token, 60,098-character prompt, cold / cached | 2.39 / 0.72 s | – |
| KV pool (memory share 0.80) | 4.59 M tokens | – |

¹ Internal scenarios, not published ([why](../../methodology.md#what-stays-internal-and-why)).

## Notes

- **No tool calls without thinking.** In 10 of the 16 tool scenarios of the domain suite the model never called a tool
  in any of nine trials; it asked for details or said it had no access to the data. The long replay, which comes with a
  real agent's tool list, still ended in a tool call 8 of 8 times. With thinking on, the model calls the tools and the
  domain score rises to 67.9, at 84 s per answer: answers to knowledge questions think up to 41,000 characters
  (median 1,100); one answer ran into the 16,384-token budget.
- **Speed:** BF16 with 3 B active parameters decodes 28 tok/s in a single stream, about a quarter of our current model
  for fast requests. A quantized checkpoint was not part of this run.
- **Not measured:** vision (text-only model), context beyond 128k, sustained load, quantized variants, three rounds
  with thinking on.
