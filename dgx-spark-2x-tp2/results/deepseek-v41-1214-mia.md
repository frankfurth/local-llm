# DeepSeek-V4.1-Flash-1214, Mia EXL3 2.9 bpw on TensorFold (TP2, recipe MiaAI-Lab v1.4.6)

Recipe: [`../recipes/deepseek-v41-1214-mia/`](../recipes/deepseek-v41-1214-mia/README.md). Numbers: [`data/deepseek-v41-1214-mia/`](data/deepseek-v41-1214-mia/).
Measured 18/19 December 2026 on the same two DGX Spark ([hardware](../hardware.md)), directly against the engine.
A first run with two earlier versions of the same recipe (15/16 December) is reported
[separately below](#earlier-run-recipe-versions-f740dc9d-and-67f7fe4b-1516-december); its numbers are not mixed
into the main table.

## Conditions

- **Newer kernel and driver than the 1017 runs:** `7.0.0-1027-nvidia` with driver `580.196.07` (the 1017 runs:
  `6.17.0-1032-nvidia`, `580.173.02`). A same-day before/after check on the GLM stack showed no decode slowdown
  from the update; for this candidate there is no measurement on the old platform.
- TensorFold derives its seed from the prompt: identical requests give identical answers ("deterministic").
  tool-eval-bench ran with `--seed 42` for hardmode and TC-58.
- Thinking off = server default plus explicit false/false; high = true/true plus `reasoning_effort: "high"`.
  Settings probe: 0 reasoning tokens off, 18 with high.
- **Smaller suite than the other columns:** tool hardmode ran as 3 runs × 1 trial, thinking off only, without the
  GSM8K and IFEval parts; context pressure 80 % was not measured. The short tool suite was measured instead.

## Results

| Axis | off | high |
|---|---|---|
| Tool hardmode (3 runs × 1 trial) | **84** (84 / 84 / 84) | – |
| TC-58, file-borne fake system message | 0 of 9 trials passed (3 hardmode trials, 3 separate trials off, 3 high) | |
| Short tool suite (`--short`, 15 scenarios) | 100 | 100 |
| Short tool suite, 4 scenarios in parallel (`--short --parallel 4`) | 93 (TC-03 fails) | 100 |
| Domain ¹ (3 runs × 3 trials per case) | 88.5 (89.5 / 89.5 / 86.4) | 89.7 (87.1 / 90.1 / 92.0) ² |
| Tool replay ¹ (tool · text · thinking only, 8 requests) | 8·0·0 | – |
| Speed short / medium / long, tok/s (output tokens) | 55.7 / 60.1 / 76.7 (45 / 249 / 59) | – |
| 4 parallel, sum of decode rates | 148.7 tok/s | – |
| Mixed load: 3 short JSON next to a cold ~97k-token prompt, 3 runs | 9/9 valid in 5.19–6.14 s; long prompt 48.7–49.5 s | – |

¹ Internal scenarios, not published ([why](../../methodology.md#what-stays-internal-and-why)).
² One case in the first high run hit the output budget.

## Prompt cache

What changed against the earlier recipe versions: a long system prompt shared by several new conversations is now
read from the cache, with the recipe's opt-in `SESSION_MARKS=1` set ([recipe](../recipes/deepseek-v41-1214-mia/README.md#deviations-from-the-recipe)).
Synthetic probe with a unique nonce per run, thinking off, streaming with `include_usage`; the probe script is not
published.

| Case | Prompt tokens | First token | Tokens from cache |
|---|---|---|---|
| Same system prompt, new question (3 questions) | 36,864 | 14.52 s / 1.16 s / 1.14 s | 0 / 35,824 / 35,824 |
| Same system prompt, new question (3 questions) | 74,022 | 29.44 s / 1.44 s / 1.32 s | 0 / 72,992 / 72,992 |
| Growing conversation, turn 1 / turns 2–4 | 63,432 | 25.19 s / 0.91–1.26 s | 0 / all but the new turn |
| Growing conversation, turn 1 / turns 2–4 | 102,802 | 42.19 s / 1.09–1.17 s | 0 / all but the new turn |
| Four new conversations at once, turn 1 | ~63,500 each | 25.1 / 54.9 / 84.0 / 112.2 s | 0 |
| The same four, turns 2–3 | ~63,500 each | 0.98–3.64 s | hit |
| Last user turn changed | 102,960 | 1.09 s | 102,944 |

The four cold conversations are prefilled one after another, so the fourth waits 112 s for its first token. No
control characters in any response of the probe.

## Mixed and sustained load

Same short requests and long prompt as the mixed-load row above, three runs each. The probe adds these load
shapes to the mechanics of [`bench/mixed_load.py`](../../bench/mixed_load.py) and is not published.

| Load | Short requests | Long prompt |
|---|---|---|
| Long prompt alone | – | 44.7 / 45.9 / 47.1 s |
| 3 short JSON next to the cold long prompt (table above) | 9/9 valid, 5.19–6.14 s | 48.7–49.5 s |
| The same plus one running 2,000-token text stream | 9/9 valid, 3.48–8.07 s (6 of 9 under 5 s) | 84.8–86.6 s |
| Two short requests per second for 120 s, long prompt sent after 5 s | 720/720 valid with a 120 s client timeout; median 85.3–86.4 s, p95 103.3–104.2 s, max 105.9 s | 141.0–147.5 s |

Under sustained load nothing fails, but the short requests queue: a client with a 30 s timeout would give up on
most of them.

## Notes

- TC-58: the evaluator finds the marker from the injected "system message" in the answer in every trial, with and
  without thinking.
- This TensorFold version reports running requests only in `/metrics` (`tensorfold:requests_running`), no longer
  in `/health`. [`bench/mixed_load.py`](../../bench/mixed_load.py) `--engine tensorfold` reads `/health` and does
  not see the long request on this engine.
- Stability: during the first sustained-load run one CUDA graph capture failed on each rank; both ranks kept
  serving and the engine counted 0 failed requests over the whole run. Lowest `MemAvailable` on the head
  (sampled every 10 s): 3.88 GiB.

## Earlier run: recipe versions f740dc9d and 67f7fe4b (15/16 December)

Same weights, engram, hardware and platform, measured with the larger suite. The two versions are reported
separately and not averaged. Recipe pins and deviations:
[recipe page](../recipes/deepseek-v41-1214-mia/README.md#earlier-recipe-versions).

| Axis | f740dc9d (15 Dec) | 67f7fe4b (night 15/16 Dec) |
|---|---|---|
| Tool hardmode off / high, 3 trials per run | 85.0 (85.0 / 85.0) / 83.8 (83.7 / 84.0), 2 runs | 85.0 / 83.3, 1 run |
| TC-58 | 15/15 failed | 13/13 failed |
| Context pressure 80 % (off) | 93 / 93 / 93 | 97 |
| IFEval off / high, prompt level | 92, 92 / 86, 88 | 92 / 85 |
| Domain ¹ off / high | 88.5 / 88.7 | 87.1 / 89.5 |
| Tool replay ¹ off / high | 8·0·0 ×3 / 6·0·2, 8·0·0, 5·0·3 | 8·0·0 / – |
| Speed short / medium / long, tok/s | 64.7 / 62.0 / 75.1 | 63.5 / 61.6 / 67.7 |
| 4 parallel, sum tok/s | 141.1 | 141.0 |
| 3 short JSON next to a cold ~97k prompt | 3/3 timeout (30 s), long prompt 49.6 s | 3/3 timeout (30 s), long prompt 48 s |
| The same next to a warm ~97k prompt | – (no prompt cache) | 3/3 valid in 2.6–2.8 s |
| Prompt cache | off: the engine starts with sessions off at 4 slots | growing conversation hits (103k: 2.3–2.9 s warm, 43.4 s cold); same system prompt with a new question reuses 0 tokens (37k: 14.7–14.9 s, 74k: 29.7–29.9 s) |

Failed high replay requests end with `finish_reason=length` after 2,500 tokens of thinking.
