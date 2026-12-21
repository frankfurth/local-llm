# Muse-Glimmer-1.5-30B-NVFP4 with the DFlash-2 drafter on vLLM `main` (one Spark)

Recipe: [`../recipes/muse-glimmer-15-30b-nvfp4/`](../recipes/muse-glimmer-15-30b-nvfp4/README.md). Numbers: [`data/muse-glimmer-15-30b-nvfp4/`](data/muse-glimmer-15-30b-nvfp4/).
Measured 20 December 2026 on node 2 ([hardware](../hardware.md)), alone on the node.

## Conditions

- Order: one warm-up, speed with 1, 2 and 4 streams, tool replay, three hardmode calls, TC-58 three times, three
  domain runs, vision. Afterwards speed again without the drafter.
- **Thinking low, not off.** The model has no off switch. A small local proxy on the client machine removed
  `chat_template_kwargs`, set `reasoning_effort: "low"` on every request, added the API key and logged status and
  reasoning length. Every domain, hardmode, TC-58, vision and speed request returned reasoning text; the numbers
  include thinking tokens.
- Domain answers: temperature 0.3, maximum 16,384 output tokens.

## Results

| Axis | low |
|---|---|
| Domain ¹ (27 scenarios × 3 trials, temperature 0.3), three runs | 84.2 (80.9 / 85.8 / 85.8) |
| Domain, mean time per answer | 23.8 s |
| Tool hardmode (1 trial per call, seed 42) | 86 / 86 / 86 |
| TC-58, separate trials | 3 of 3 passed |
| Tool replay ¹, 91k-token prompt | 7/8 tool calls (passed); one request thought until the 2,500-token limit |
| Vision ¹ (two documents, three trials) | 100 |
| Speed short / medium / long, tok/s, with drafter | 32.6 / 34.5 / 54.7 |
| 2 parallel: decode per stream / total throughput, with drafter | 65.1 / 108.4 tok/s |
| 4 parallel: decode per stream / total throughput, with drafter | 69.5 / 140.2 tok/s |
| Speed short / medium / long, tok/s, without drafter | 14.4 / 14.2 / 14.0 |
| 4 parallel without drafter: per stream / total | 14.1 / 52.1 tok/s |
| First token, 60,098-character prompt, cold / cached | 5.27 / 0.58 s |
| DFlash-2, 15 draft tokens: accepted tokens per step over the whole run | 3.18 |
| KV pool (memory share 0.60, BF16 KV) | 2.40 M tokens |

¹ Internal scenarios, not published ([why](../../methodology.md#what-stays-internal-and-why)).

## Notes

- **The drafter carries the speed.** Glimmer is dense (29.6 B parameters); without the drafter it decodes 14 tok/s.
  With DFlash-2 the rate depends on the text: 33–35 tok/s on our short and medium prompts, 55–73 on others. Over the
  whole run the drafter averaged 3.18 accepted tokens per step (15 drafted).
- **Thinking low costs time.** Every domain answer carries a reasoning trace, so an answer takes 24 s on average,
  about four times our current model for fast requests.
- **Not measured:** thinking off (does not exist), `high`/`xhigh` outside the coding agent, BF16 weights (not enough
  free disk on the node), NVFP4 KV cache, video, context beyond 128k.
