# local-llm

Measurements of local LLM stacks on our own hardware: tool calling under adversarial conditions, prompt injection
through files, context pressure, instruction following, decode speed and mixed load (short requests next to a long
prompt). Every run comes with its recipe (the pins we used, the deviations from upstream, and what could not be
pinned) and the scripts to measure it again. Some components cannot be rebuilt exactly; each run's README lists
them per candidate.

## Runs

| Hardware | Date | Models | Key result | Folder |
|---|---|---|---|---|
| 2× NVIDIA DGX Spark (GB10), tensor parallel 2 | Dec 2026 | GLM-5.3-Flash NVFP4; DeepSeek-V4.1-Flash-1017 in three EXL3 quantizations; DeepSeek-V4.1-Flash-1214 EXL3 (Mia recipe v1.4.6) | GLM resists a file-borne prompt injection in every trial and leads tool calling; DeepSeek 1017 decodes 44–75 % faster but fails the injection test every time; DeepSeek 1214 reuses a shared system prompt from cache and answers short requests next to a long prompt within 6.2 s, but fails the injection test every time too | [`dgx-spark-2x-tp2/`](dgx-spark-2x-tp2/README.md) |
| 1× NVIDIA DGX Spark (GB10), single GPU | Dec 2026 | Qwen4-35B-A3B FP8; Qwen4-35B-A3B NVFP4 with MTP and with the DFlash2 drafter; Qwen3.6-35B-A3B NVFP4 as reference; Nemotron-Labs-Cascade-3-30B-A3B BF16; Muse-Glimmer-1.5-30B NVFP4 with DFlash-2 | Qwen4 NVFP4 with MTP decodes 62–74 tok/s, about 60 % faster than FP8, and passes a long tool replay that Qwen3.6 fails, but loses 9 points against FP8 on German domain questions and writes Chinese characters; Qwen3.6 stays faster (97–126 tok/s); the DFlash2 drafter reaches 51 tok/s on stock vLLM; Glimmer 1.5 beats Qwen3.6 on German domain questions but always thinks and decodes 33–55 tok/s; Cascade-3 calls no tools with thinking off | [`dgx-spark-1x/`](dgx-spark-1x/README.md) |
| Strix Halo workstation (Ollama, Vulkan) and 1× DGX Spark | Dec 2026 | Decision models over `/v1/systemone`: clef-flash (reference), clef-2, Nemotron-3.5-Decision-8B (Ollama and vLLM) | clef-2 passes our switching rule narrowly and only on quality (95.1 % against 89.9 % at 80 % coverage, range 2.9–7.6 points; measured on a different machine than the reference); Nemotron is best at spotting unclear messages but 8.5–9.9 points below the reference overall | [`decision/`](decision/README.md) |

More hardware follows.

## Layout

- [`methodology.md`](methodology.md): axes, thinking switches, what stays internal.
- [`bench/`](bench/): probe scripts (`speed.py`, `parallel4.py`, `mixed_load.py`) and how we call and patch
  tool-eval-bench ([`bench/teb.md`](bench/teb.md)).
- `<hardware>/`: hardware description, recipes per candidate, results with the numbers as JSON.

## License

Code under the [MIT License](LICENSE), text and results under [CC BY 4.0](LICENSE-docs). Third-party material keeps
its own license: [`NOTICE`](NOTICE); the files derived from Apache-2.0 projects are under the
[Apache License 2.0](LICENSE-APACHE). Credits for the stacks and models are in each run's README.
