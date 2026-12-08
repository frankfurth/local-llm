#!/usr/bin/env python3
"""Quick speed test: what a user actually feels, in a few minutes.

Measured:
  * TTFT     time to the first streamed delta of any kind (content or reasoning)
  * Decode   tokens/s after the first token (pure generation)
  * Cache    TTFT of a large prompt without and with a prefix-cache hit
  * Parallel what each stream keeps when several requests run at once

Notes:
  * Thinking is OFF. With thinking on you measure the reasoning trace, not the model's speed.
  * Token counts come from `usage.completion_tokens`, NOT from counted SSE chunks: with
    speculative decoding several tokens arrive in one chunk.
  * Measure directly against the engine, not through a gateway or proxy. A proxy with
    per-key concurrency limits measures its own queue, and the extra hop distorts TTFT.
  * The prompt classes (short / medium / long) and their max_tokens (150 / 600 / 400) match
    the internal runs these results come from; the prompt texts here are neutral replacements of
    similar length, so numbers are comparable but not byte-identical.

Usage:
    # API key, if the server needs one: environment variable API_KEY
    python3 speed.py --base-url http://<HEAD_IP>:8000/v1 --model <MODEL> [--json-file out.json]
"""
import argparse
import json
import os
import statistics
import threading
import time
import urllib.request

# Filler for the long prompt: generated from one paragraph so the file stays small.
FILLER = ("The old harbor town wakes slowly: fishing boats return, bakers open their shutters, "
          "and the first tram rattles along the quay past the market hall. ")

TASKS = [
    ("short",  "Answer in one sentence: What does a thermostat do?", 150),
    ("medium", "Explain in about 200 words the difference between a public library "
               "and a bookshop for someone new to a city.", 600),
    ("long",   None, 400),   # prompt is built from FILLER below (~8k tokens)
]


def build_long_prompt(target_chars=32000):
    text = (FILLER * (target_chars // len(FILLER) + 1))[:target_chars]
    return ("Here is an excerpt from a document:\n\n" + text +
            "\n\nSummarize in three bullet points what it is about.")


def once(base, model, key, prompt, max_tokens, timeout):
    """One streaming call. Returns TTFT, total duration and completion tokens."""
    payload = {
        "model": model, "max_tokens": max_tokens, "temperature": 0, "stream": True,
        "stream_options": {"include_usage": True},
        "chat_template_kwargs": {"thinking": False, "enable_thinking": False},
        "messages": [{"role": "user", "content": prompt}],
    }
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(base.rstrip("/") + "/chat/completions",
                                 data=json.dumps(payload).encode(), headers=headers)
    t0 = time.time()
    ttft = None
    tokens = 0
    with urllib.request.urlopen(req, timeout=timeout) as r:
        for raw in r:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data: "):
                continue
            rest = line[6:]
            if rest == "[DONE]":
                break
            try:
                chunk = json.loads(rest)
            except ValueError:
                continue
            # Timestamp on the FIRST delta of any kind, reasoning included.
            if ttft is None and chunk.get("choices"):
                d = chunk["choices"][0].get("delta") or {}
                if d.get("content") or d.get("reasoning") or d.get("reasoning_content"):
                    ttft = time.time() - t0
            if chunk.get("usage"):
                tokens = chunk["usage"].get("completion_tokens") or tokens
    total = time.time() - t0
    return {"ttft": ttft if ttft is not None else total, "total": total, "tokens": tokens}


def decode_rate(x):
    return (x["tokens"] - 1) / (x["total"] - x["ttft"])


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base-url", required=True, help="OpenAI-compatible base, e.g. http://<HEAD_IP>:8000/v1")
    p.add_argument("--model", required=True)
    p.add_argument("--label", default=None)
    p.add_argument("--trials", type=int, default=3)
    # Match the stream count to the engine's slots (--max-num-seqs); report it with every number.
    p.add_argument("--parallel", type=int, default=2)
    p.add_argument("--timeout", type=int, default=300)
    p.add_argument("--json-file", default=None)
    a = p.parse_args()
    key = os.environ.get("API_KEY") or None

    print(f"  speed test · {a.label or a.model}")
    results = {}

    # --- single stream, three lengths --------------------------------------
    for name, question, max_tok in TASKS:
        if question is None:
            question = build_long_prompt()
        runs = []
        for _ in range(a.trials):
            try:
                runs.append(once(a.base_url, a.model, key, question, max_tok, a.timeout))
            except Exception as e:  # noqa: BLE001
                print(f"    {name:7s} ERROR: {str(e)[:90]}")
                break
        if not runs:
            continue
        ttft = statistics.median(x["ttft"] for x in runs)
        rates = [decode_rate(x) for x in runs if x["total"] > x["ttft"] and x["tokens"] > 1]
        dec = statistics.median(rates) if rates else 0
        tok = statistics.median(x["tokens"] for x in runs)
        print(f"    {name:7s} TTFT {ttft:5.2f}s · decode {dec:5.1f} tok/s · {tok:.0f} tokens")
        results[name] = {"ttft_s": round(ttft, 2), "decode_tok_s": round(dec, 1), "tokens": tok}

    # --- prefix cache: without vs. with --------------------------------------
    # Two cases, otherwise the test measures nothing:
    #   WITHOUT - every call has a unique prefix, a hit is impossible
    #   WITH    - exactly the same prompt twice, the second one must hit
    # The prompt must be large; at 8k tokens the overhead is larger than the gain.
    big = build_long_prompt(60000)

    def cache_counters():
        """Hit rate straight from the engine (vLLM metrics), if available."""
        try:
            root = a.base_url.rstrip("/").rsplit("/v1", 1)[0]
            with urllib.request.urlopen(root + "/metrics", timeout=15) as r:
                txt = r.read().decode("utf-8", "replace")

            def value(name):
                for line in txt.splitlines():
                    if line.startswith("vllm:" + name):
                        return float(line.rsplit(" ", 1)[1])
                return 0.0
            return value("prefix_cache_queries_total"), value("prefix_cache_hits_total")
        except Exception:  # noqa: BLE001
            return None, None

    try:
        q0, h0 = cache_counters()
        without = [once(a.base_url, a.model, key, f"Case {time.time_ns()}-{i}\n" + big, 120, a.timeout)
                   for i in range(2)]
        same = "Case fixed\n" + big
        once(a.base_url, a.model, key, same, 120, a.timeout)          # fills the cache
        with_ = once(a.base_url, a.model, key, same, 120, a.timeout)  # should hit
        q1, h1 = cache_counters()
        t_without = statistics.median(x["ttft"] for x in without)
        factor = t_without / with_["ttft"] if with_["ttft"] > 0 else 0
        rate = None
        if None not in (q0, h0, q1, h1) and (q1 - q0) > 0:
            rate = round((h1 - h0) / (q1 - q0) * 100, 1)
        print(f"    cache    TTFT without {t_without:5.2f}s · with {with_['ttft']:5.2f}s · factor {factor:4.1f}x"
              + (f" · engine hit rate {rate:.0f} %" if rate is not None else ""))
        results["prefix_cache"] = {"prompt_chars": len(big), "ttft_without_cache_s": round(t_without, 2),
                                   "ttft_with_cache_s": round(with_["ttft"], 2), "factor": round(factor, 1),
                                   "engine_hit_rate_percent": rate}
    except Exception as e:  # noqa: BLE001
        print(f"    cache    ERROR: {str(e)[:80]}")

    # --- parallel load: what is left per stream? ------------------------------
    # Every stream gets a DIFFERENT prompt; identical prompts would hit the prefix cache.
    done, lock = [], threading.Lock()

    def work(n):
        question = (f"Case {n}: " + FILLER * (3 + n) + "\nSummarize the situation in three bullet points.")
        try:
            r = once(a.base_url, a.model, key, question, 600, a.timeout)
            with lock:
                done.append(r)
        except Exception:  # noqa: BLE001
            pass

    t0 = time.time()
    threads = [threading.Thread(target=work, args=(i,)) for i in range(a.parallel)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    wall = time.time() - t0
    ok = [x for x in done if x["total"] > x["ttft"] and x["tokens"] > 1]
    if ok:
        # Two different quantities:
        #   decode_per_stream = generation rate of one stream, WITHOUT waiting time
        #   throughput_total  = all tokens / wall time, WITH waiting and TTFT
        per_stream = statistics.median(decode_rate(x) for x in ok)
        decode_sum = sum(decode_rate(x) for x in ok)
        throughput = sum(x["tokens"] for x in done) / wall
        parallel = throughput > per_stream
        print(f"    parallel x{a.parallel}  decode/stream {per_stream:5.1f} · decode sum {decode_sum:5.1f} · "
              f"throughput {throughput:5.1f} tok/s · wall {wall:.1f}s ({len(done)}/{a.parallel})"
              + ("" if parallel else "  WARNING: not really parallel (slot limit?)"))
        results[f"parallel_{a.parallel}"] = {
            "decode_per_stream_tok_s": round(per_stream, 1), "decode_sum_tok_s": round(decode_sum, 1),
            "throughput_total_tok_s": round(throughput, 1), "really_parallel": parallel,
            "wall_s": round(wall, 1), "successful": len(done)}

    if a.json_file:
        with open(a.json_file, "w") as f:
            json.dump({"label": a.label or a.model, "model": a.model, "trials": a.trials,
                       "results": results}, f, indent=2)
        print(f"  written: {a.json_file}")


if __name__ == "__main__":
    main()
