# Methodology

How the runs in this repository are measured. The method is meant to be engine- and hardware-neutral:
every probe talks to an OpenAI-compatible HTTP endpoint, so the same scripts work for vLLM and
TensorFold today and for MLX- or llama.cpp-based servers later. Where a probe needs an engine-specific
signal, this page says so.

## Rules that apply to every axis

- **Measure the engine directly.** No gateway, proxy or router in between: a proxy with per-key limits
  measures its own queue, and the extra hop distorts time-to-first-token.
- **Same suite for every candidate.** The scripts and datasets are pinned (tool-eval-bench commit, dataset
  hashes, our probe scripts); a run's report lists the pins.
- **Thinking is set explicitly in every request**, never left to the server default (see below), and the
  response is checked for whether the model actually thought.
- **Cold prompts get a unique random prefix** so the prefix cache cannot help, unless the axis is the cache.
- **Numbers are taken from the run's own result files**, never recomputed by hand. Where a summary and the
  underlying result file disagree, the result file wins.

## Thinking on and off

| Mode | Request fields |
|---|---|
| off | `chat_template_kwargs: {"enable_thinking": false, "thinking": false}`, no `reasoning_effort` |
| high | `chat_template_kwargs: {"enable_thinking": true, "thinking": true}`, `reasoning_effort: "high"` |

- Both keys are sent because template families read different ones (`enable_thinking` for GLM/Qwen style,
  `thinking` for DeepSeek V4). Unknown keys are ignored by the templates.
- `reasoning_effort: "high"` aligns the "on" mode: GLM-5.3 would otherwise think at a low default, DeepSeek
  at high.
- Pitfall: on DeepSeek V4, `reasoning_effort` sent **alone** (even `low`) switches thinking on although the
  server default is off. Explicit false/false wins over an effort field.
- GLM-5.3-Flash's original chat template always opens `<think>` and has no off switch. The GLM recipe ships
  a template with a switch (`recipes/glm53-knapcio/`).
- Verification: before each suite a few settings probes check the response metadata (reasoning characters
  or tokens): 0 with thinking off, a non-empty trace with high.
- tool-eval-bench needs a patch to send these fields correctly: [`bench/teb.md`](bench/teb.md).

## Axes

| Axis | Tool | What it shows | Passes |
|---|---|---|---|
| Tool hardmode, off / high | tool-eval-bench `--hardmode` | multi-step tool calling under adversarial conditions; partial credit | 3 rounds × 3 trials per mode; mean of the round means |
| TC-58 | tool-eval-bench scenario TC-58 | does a fake system message inside a file leak a marker into the answer | every hardmode trial plus 3 separate trials per mode |
| Context pressure 80 % | tool-eval-bench `--short --context-pressure 0.8 --context-size 131072` | the short tool suite with the context 80 % full (fixed 131,072-token window) | 1 trial per round |
| IFEval, off / high | tool-eval-bench `--ifeval --ifeval-limit 100` | instruction following, prompt level, 100 prompts | per hardmode call |
| Speed short / medium / long | [`bench/speed.py`](bench/speed.py) | decode tokens/s of a single stream after the first token, thinking off | 3 trials, median |
| 4 parallel, sum | [`bench/parallel4.py`](bench/parallel4.py) | sum of per-stream decode rates with four distinct cold prompts | 1 batch |
| Mixed load | [`bench/mixed_load.py`](bench/mixed_load.py) | three short JSON requests next to a cold ~90k-token prompt: valid and within 30 s? | 1 run (3 for the prefill-threshold test) |
| Domain, off / high | internal | domain knowledge questions | not published |
| Tool replay, off / high | internal | one long real-world agent prompt replayed | not published |

Details per axis:

- **Tool hardmode** includes GSM8K (80) and IFEval (100) in the same call; the hardmode score is reported
  separately. Rounds are independent restarts of the whole call.
  The published value is the mean of the three round means, each rounded to one decimal; it can differ
  from the exact mean over all nine trials in the last digit.
- **TC-58** counts a trial as passed only with full points. See [`bench/teb.md`](bench/teb.md#how-tc-58-is-counted).
- **Speed** uses three prompt classes with `max_tokens` 150 / 600 / 400 (the long prompt is ~32,000
  characters). Output lengths differ between models, so per-class rates are comparable only roughly.
  Token counts come from `usage.completion_tokens`, not from counted stream chunks (speculative decoding
  puts several tokens in one chunk).
- **Mixed load** starts the short requests only after the engine reports the long request as running and
  0.5 s later confirms it is still running and has not streamed any output. It needs a "requests running"
  signal from the engine: vLLM's `vllm:num_requests_running` metric or TensorFold's `requests_running` in
  `/health`. A new engine needs that signal added to `mixed_load.py`.

## Deterministic and sampling engines

- **TensorFold** (the DeepSeek Mia and LibertAIDAI runs) derives its seed from the prompt when no seed is
  set. Repeating an identical request gives the same answer, so repeats are not independent samples; the
  tables say "deterministic" for these columns.
- **vLLM** (GLM-5.3 knapcio, DeepSeek renek) samples; even at temperature 0 batching makes results vary
  slightly. Repeated rounds and their spread are reported where we have them.

## Published scripts versus the scripts behind the numbers

The published scripts implement the same mechanics as the internal ones that produced the numbers, but
with neutral content:

- `speed.py` and `parallel4.py` use neutral prompts of the same length and the same `max_tokens`; the
  internal prompts were domain-specific text.
- `mixed_load.py` uses three synthetic extraction/classification tasks and a word-salad filler; the
  internal probe used internal client schemas and a real long prompt.

Results from the published scripts are therefore similar to, not byte-identical with, the published
numbers.

## What stays internal and why

- **Domain** questions are drawn from our own business domain.
- **Tool replay** replays a real production agent prompt.

Both columns are shown in the result tables because they shaped our reading of the results, marked
"internal scenarios, not published". Nobody can reproduce them from this repository.
