# Qwen4-35B-A3B NVFP4 (GBNetwork) with the DFlash2 drafter on vLLM `main` (one Spark)

Recipe: [`../recipes/qwen4-35b-a3b-nvfp4-dflash2/`](../recipes/qwen4-35b-a3b-nvfp4-dflash2/README.md). Numbers: [`data/qwen4-35b-a3b-nvfp4-dflash2/`](data/qwen4-35b-a3b-nvfp4-dflash2/).
Measured 19 December 2026 on node 2 ([hardware](../hardware.md)), directly against the engine, alone on the node.

## Conditions

- Same image, weights and flags as the [MTP run](qwen4-35b-a3b-nvfp4-mtp.md); the drafter with 7 draft tokens replaces
  the MTP head. Two variants of the hidden-state tap (`hc_mix`, `hc_mean`).
- Only speed and tool replay. Domain and tool suites were to follow only at 80 tok/s or more.
- Thinking off on every request; the replay sends `reasoning_effort` `none` or `low` instead.

## Results

| Axis | `hc_mix` | `hc_mean` |
|---|---|---|
| Speed short / medium / long, tok/s (output tokens) | **51.3 / 50.9 / 51.2** (33 / 323 / 87) | 40.8 / 40.0 / 50.0 (35 / 311 / 110) |
| 4 parallel: decode per stream / sum / total throughput | **47.4 / 203.2 / 90.0** tok/s | 31.9 / 126.0 / 86.5 tok/s |
| First token, 60,098-character prompt, cold / cached | 1.75 / 0.13 s | 1.77 / 0.13 s |
| Accepted tokens per step (7 draft tokens) | **1.91** | 1.59 |
| Tool replay ¹, 96k-token prompt, `reasoning_effort` `none` / `low` | 8/8 / 8/8 tool calls | 8/8 / 8/8 tool calls |
| KV pool (memory share 0.70) | 1.43 M tokens | 1.43 M tokens |
| Domain, tool hardmode, context pressure, short suite | not measured | not measured |

¹ Internal scenarios, not published ([why](../../methodology.md#what-stays-internal-and-why)).

## Notes

- With 1.9 accepted tokens per step the drafter gains nothing over the MTP head (also 1.91, with 2 draft tokens) and
  costs speed and half of the KV pool. Its model card reports 2.8 to 5.8 under SGLang with block verification on a
  GB300, against its own NVFP4 target and with thinking on; none of that holds here.
- Third-party patched builds report higher rates with this drafter; see the
  [recipe](../recipes/qwen4-35b-a3b-nvfp4-dflash2/README.md#third-party-numbers). We did not reproduce them with
  stock vLLM `main`.
