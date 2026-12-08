# Recipe: DeepSeek-V4.1-Flash-1017, LibertAIDAI EXL3 2.9 bpw on TensorFold (TP2)

Results: [`../../results/deepseek-v41-libertaidai.md`](../../results/deepseek-v41-libertaidai.md). Hardware: [`../../hardware.md`](../../hardware.md).

Recipe, engine, image, host tunings and start command are the same as for the Mia run:
[`../deepseek-v41-mia/README.md`](../deepseek-v41-mia/README.md). This weight pack is the one the recipe's own
published numbers use. Only the differences are listed here.

## Components that differ

| Component | Pin | Public source |
|---|---|---|
| Weights | `LibertAIDAI/DeepSeek-V4.1-Flash-1017-EXL3-2.9bpw` @ `afc7aa0aab98ee735c0f54e0a122019af1ac08f1` (43 shards, EXL3 2.9 bpw, head 6 bit); all files match the recipe's `weights.sha256` | Hugging Face, no token needed |
| Chat template | the pack ships none; the recipe's template (sha256 `defbdfc2a28ea921d9ad4c6be7244fa82c53f6d552507527a944ad4cbdd24a6d`, the recipe's stated output hash) is placed read-only in the model directory | recipe `scripts/patch_template.py` |
| Tokenizer | from the pack | Hugging Face |

**Not fully reproducible:** **image** (local build, no registry digest), as for the Mia run.

## Deviations from the recipe

Same as the Mia run except the weight pack, which here is the recipe's own. In addition the worker read the model
directory over a read-only network mount instead of a local copy (no effect on serving).

## Measured

- Weights up to layer 39: 95.4 GiB after 188 s (head) and 203 s (worker); 99.0 GiB including the drafter.
- Ready after 237 s (head) and 236 s (worker). Allocator ceiling about 106 GiB per rank.
- Lowest `MemAvailable` under mixed load: 2.6 GiB head, 3.3 GiB worker; no OOM.

## Thinking

As for the Mia run. Settings probe with `reasoning_effort: "high"`: 89 reasoning tokens; `reasoning_effort: "low"`
alone switches thinking on (22 reasoning tokens), explicit false/false keeps it off (0).
