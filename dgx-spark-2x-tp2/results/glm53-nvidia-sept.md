# GLM-5.3-Flash NVFP4, standard image (September 2026, historical)

Measured on 8 September 2026 on the same two DGX Spark, before the knapcio stack. **Only historically comparable:**

- Engine: the standard image `tonyd2wild/vllm-glm53-flash:sm121-v11-dflash2` with NVIDIA's chat template
  `chat_template_mm.jinja`, not the knapcio stack and not the template with a thinking switch.
- Weight revision and template hash were not pinned.
- Only without thinking, and that was requested, not verified in the responses.
- An earlier tool-eval-bench setup (2.0.6 without the thinking patch; not the December suite), one hardmode call
  with 3 trials. No separate TC-58 trials and no context-pressure, IFEval, 4-parallel or mixed-load runs.

| Axis | off |
|---|---|
| Tool hardmode | 87 ¹ |
| TC-58 | 2 of 2 points (in each of the 3 hardmode trials) |
| Domain ² | 92.6 |
| Speed short / medium / long, tok/s (output tokens) | 24.2 / 19.9 / 27.6 (34 / 363 / 78) |

¹ Score of the hardmode call as reported at the time (the last of three trials). The mean of the three trials is
88.3.
² Internal scenarios, not published ([why](../../methodology.md#what-stays-internal-and-why)).

What the column shows: on the same hardware and with the same domain score, the knapcio stack decodes about twice
as fast as this September setup.
