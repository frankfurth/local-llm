# Decision models (December 2026)

Decision models do not write text. They answer a set of questions about an input in one call: pick one option, a
yes/no probability, or a level on a scale. Each answer comes with a probability. We use one for sorting short German
messages, and we asked whether a newer model should replace it. The candidates were clef-2 and
Nemotron-3.5-Decision-8B, and the reference was clef-flash. All three speak the Ollama `/v1/systemone` API, and vLLM
serves the same API for Nemotron.

## Summary

- **clef-2 meets our switching rule, narrowly and only on quality.** At 80 % coverage it is right on 95.1 % of the
  answers, against 89.9 % for clef-flash. That is 5.2 points, with a 95 % range of 2.9 to 7.6, so it is barely above
  the 5-point threshold and the range reaches below it. Overall accuracy is 2.1 points higher, which is not secured
  (range −0.2 to 4.4). Calibration is slightly better (ECE 0.054 against 0.062).
- **clef-2 was measured on a different machine than the reference.** It ran on a DGX Spark, clef-flash on a Strix
  Halo workstation, so the speed numbers are not comparable. clef-2 brings a 65,536-token context in its model file.
  With that context it used about 59 GiB of unified memory on the Spark according to `free`, while `ollama ps` showed
  43 GB. It did not fit into the memory that was free on the Strix Halo machine, so we have no speed number for it
  there.
- **Nemotron-3.5-Decision does not meet the rule.** It is 8.5 to 9.9 points below the reference and calibrated worse
  (ECE 0.137 to 0.156).
  - It is the best of the three at the topic question (95.9 %) and at spotting messages that fit no topic or two
    topics equally: it found 26 of 32, against 7 for clef-flash, and gave no false alarm on the 140 clear ones.
  - It pays for that elsewhere. It marks 36 of 139 non-urgent messages as urgent (clef-flash: 12), and it rates most
    neutral messages as friendly.
- **Images do not separate the models.** clef-flash and clef-2 both answer all 38 image questions correctly.

## Results

Quality is from run 1, speed from both runs without the cold request. The ranges are 95 %, from a paired bootstrap over
case IDs (1,000 draws, seed 429). Nemotron does not read images, so only its text questions count.

| Measure | clef-flash (reference) · Strix Halo, Ollama | clef-2 · DGX Spark, Ollama | Nemotron · Strix Halo, Ollama | Nemotron · DGX Spark, vLLM |
|---|---:|---:|---:|---:|
| Questions scored, total / text / image | 534 / 496 / 38 | 534 / 496 / 38 | 496 / 496 / – | 496 / 496 / – |
| Accuracy | 83.1 % | **85.2 %** | 73.4 % | 72.0 % |
| Δ to reference, range | – | +2.1 (−0.2 to 4.4), not secured | −8.5 (−12.2 to −4.6) | −9.9 (−13.7 to −6.3) |
| Accuracy at 80 % coverage | 89.9 % | **95.1 %** | 76.1 % | 75.8 % |
| Δ to reference, range | – | **+5.2 (2.9 to 7.6)** | −12.1 (−15.6 to −8.5) | −12.3 (−15.9 to −9.0) |
| Topic / urgent / tone (text) | 82.6 / 92.6 / 70.4 % | 86.6 / 88.9 / 76.5 % | 95.9 / 77.8 / 45.1 % | 95.9 / 78.4 / 40.1 % |
| ECE, 10 bins (text / image) | 0.062 (0.064 / 0.066) | **0.054** (0.058 / 0.019) | 0.137 | 0.156 |
| Brier, urgent | 0.051 | 0.052 | 0.164 | 0.150 |
| "Unclear" found (32 text cases) | 21.9 % | 40.6 % | **81.2 %** | **81.2 %** |
| "Unclear" chosen on a clear case | 0 % | 0 % | 0 % | 0 % |
| Warm median / p95, text | 0.526 / 0.775 s | 0.447 / 0.467 s | 1.657 / 1.740 s | 0.253 / 0.283 s |
| Warm median, image | 1.059 s | 0.675 s | – | – |
| Cold (first request after unloading) | 17.5 s | 16.6 s | 7.8 s | – (container to healthy: 92 s) |
| Same answer in run 1 and run 2 | 100 % | 100 % | 100 % | 100 % |
| Failed requests per run | 0 % | 0 % | 0 % | 0 % |
| Verdict of the tool | – | replacement recommended | no switch | no switch |

All numbers as JSON: [`results.json`](results.json).

**Switching rule.** A candidate is recommended only if all of these hold against the reference:
1. at least 5 points more accuracy at 80 % coverage;
2. overall accuracy not lower;
3. warm median under 2 s for text;
4. ECE not higher;
5. to replace the reference, image accuracy not lower.

The 5 points are a practical threshold, not a significance test. For clef-2, point 3 holds on the Spark but is not
shown for the reference's machine.

## How it is measured

- **Test set.** 172 invented German text messages and 25 generated images. Each message gets three questions:
  - topic, `choice` with 9 options including "unclear";
  - urgent, `noul`;
  - tone, `score` with 4 levels.

  Each image gets two questions: document type (`choice`) and amount above 500 (`noul`).
- **Labels.** One model wrote and labelled the cases, a second one labelled them blind. Cases whose topic labels
  disagreed were dropped (3 of 175), and single questions that disagreed were not scored. 32 text cases (18.6 %) are
  "unclear": two topics weigh the same, or the message does not belong at all.
- **The test set is internal.** It is written for one business, and its wording stays private. This folder has the
  tool and three neutral example cases ([`example-cases.jsonl`](example-cases.jsonl)) that show the format.
- **Runs.** One request per case with all of its questions, two runs per model, the model unloaded before run 1.
- **Confidence.** The probability of the chosen answer: `probabilities[choice]`, `max(p, 1−p)` or
  `probabilities[level]`. The server's own `confidence` is an entropy measure and is only recorded.
- **Accuracy at 80 % coverage.** Sort all answers by confidence and score the top 80 %.

## Pins

| Row | Runtime | Model | Pin |
|---|---|---|---|
| Reference | Ollama 0.40.25, Vulkan, AMD Ryzen AI Max (Radeon 8060S, 128 GB unified memory) | `clef-flash:9b-q8_0` | digest `73e026ff389b`, context 16,384 from the model file |
| clef-2 | `ollama/ollama:0.40.25` (arm64), CUDA, NVIDIA DGX Spark (GB10) | `clef-2:35b-a3b-q4_K_M` | digest `513eef2f6e44`; source Cloudflare/clef-2 rev `0fe0dd34`; context 65,536 from the model file |
| Nemotron, Ollama | Ollama 0.40.25, Vulkan, same machine as the reference | `nemotron-3.5-decision:8b` | digest `a01f9cae4622`, NVFP4 |
| Nemotron, vLLM | `vllm/vllm-openai:nemotron-3.5-decision-8b` (arm64, `sha256:8e173ec0c091…`), DGX Spark | `nvidia/NVIDIA-Nemotron-3.5-Decision-8B-NVFP4` | rev `c6b695cf42f0130b159163e580d1af765c9fd804`; `--max-model-len 32768 --max-num-batched-tokens 32768`, `VLLM_BATCH_INVARIANT=1` |

## Limits

- The cases are invented and labelled by two models, not by people who answer such messages. How the numbers carry
  over to real messages was not measured.
- clef-2 and the reference ran on different hardware with different contexts. Speed and memory depend on that;
  whether quality does was not measured.
- `ollama ps` (column SIZE) did not show the whole memory clef-2 needed. Plan memory from `free` or from Ollama's
  memory-fit log line, not from SIZE.
- The image set is too easy to separate the reference and clef-2.
- The two Nemotron rows are different forms of the same model: GGUF NVFP4 on Vulkan, and the NVFP4 checkpoint on
  vLLM. They differ by 1.4 points overall; we did not break that down.

## Run it

Python 3 with the standard library; image cases also need Pillow. The code and the question texts are in German, as
used internally.

```bash
# one model, text only, against an Ollama server
python3 lauf.py --base-url http://127.0.0.1:11434 --model <model> --name reference --out reference.json \
  --faelle example-cases.jsonl --nur-text --laeufe 2 --kalt-befehl "ollama stop <model>" --ollama-ps
python3 lauf.py --base-url http://127.0.0.1:11434 --model <candidate> --name candidate --out candidate.json \
  --faelle example-cases.jsonl --nur-text --laeufe 2 --kalt-befehl "ollama stop <candidate>" --ollama-ps
# metrics and switching rule; the first file is the reference
python3 auswerten.py reference.json candidate.json --nur-text --md summary.md --json summary.json
```

- For a server that needs a key, `--schluessel-env <NAME>` reads it from that environment variable; the key never
  appears on the command line or in the results.
- For vLLM, add `--ladezeit <seconds to healthy>` instead of `--kalt-befehl`.
- Results never contain the message text, only the case ID.
- Existing result files are not overwritten.

| File | What it does |
|---|---|
| [`systemone.py`](systemone.py) | client for `/v1/systemone`, reads both the Ollama and the vLLM answer format, validity check |
| [`faelle.py`](faelle.py) | case format, the fixed questions, case validation |
| [`bilder.py`](bilder.py) | deterministic image cases from a parameter file (ours is internal) |
| [`lauf.py`](lauf.py) | runner: all cases in order, one request per case, results as JSON and JSONL |
| [`auswerten.py`](auswerten.py) | metrics, paired bootstrap, switching rule |
| [`schein_server.py`](schein_server.py), `test_*.py` | fake server and tests: `python3 -m unittest` (tests that need the internal test set are skipped) |

## Credits and licenses

- clef-2 by Cloudflare, Apache License 2.0. clef-flash, Apache License 2.0.
- Nemotron-3.5-Decision-8B by NVIDIA, OpenMDW-1.1.
- Ollama, vLLM.
- The tool in this folder is under the MIT License of this repository.
