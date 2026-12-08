#!/usr/bin/env python3
"""Four (or N) parallel streams with distinct cold prompts; reports per-stream decode and the sum.

Each stream gets a unique prefix (no prefix-cache hits) and a prompt of a different length
(FILLER x (3 + n)), max_tokens 600, temperature 0, thinking off. Reported:
  * decode_per_stream  median generation rate of one stream (after its first token)
  * decode_sum         sum of the per-stream generation rates (the "4 parallel, sum tok/s" column)
  * throughput_total   all completion tokens / wall time (includes prefill and waiting)

Usage:
    # API key, if the server needs one: environment variable API_KEY
    python3 parallel4.py --base-url http://<HEAD_IP>:8000/v1 --model <MODEL> [--streams 4] [--out p4.json]
"""
import argparse
import json
import os
import statistics
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from speed import FILLER, once  # noqa: E402


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--base-url", required=True, help="OpenAI-compatible base, e.g. http://<HEAD_IP>:8000/v1")
    p.add_argument("--model", required=True)
    p.add_argument("--streams", type=int, default=4)
    p.add_argument("--max-tokens", type=int, default=600)
    p.add_argument("--timeout", type=int, default=300)
    p.add_argument("--out", default=None)
    a = p.parse_args(argv)
    key = os.environ.get("API_KEY") or None

    results, lock, stamp = [], threading.Lock(), time.time_ns()

    def run(n):
        prompt = f"Parallel probe {stamp}-{n}: " + FILLER * (3 + n) + "\nSummarize the situation in three bullet points."
        try:
            r = once(a.base_url, a.model, key, prompt, a.max_tokens, a.timeout)
            r["index"] = n
        except Exception as e:  # noqa: BLE001
            r = {"index": n, "error": type(e).__name__}
        with lock:
            results.append(r)

    t = time.monotonic()
    threads = [threading.Thread(target=run, args=(i,)) for i in range(a.streams)]
    for x in threads:
        x.start()
    for x in threads:
        x.join()
    wall = time.monotonic() - t
    ok = [r for r in results if "error" not in r and r["tokens"] > 1 and r["total"] > r["ttft"]]
    rates = [(r["tokens"] - 1) / (r["total"] - r["ttft"]) for r in ok]
    d = {"parallel": a.streams, "thinking_requested": False, "temperature": 0, "max_tokens": a.max_tokens,
         "cold_unique_prefix": True, "successful": len(ok), "wall_seconds": wall,
         "decode_per_stream": statistics.median(rates) if rates else None,
         "decode_sum": sum(rates) if rates else None,
         "throughput_total": sum(r["tokens"] for r in ok) / wall if ok else None,
         "streams": sorted(results, key=lambda r: r["index"])}
    print(json.dumps({k: v for k, v in d.items() if k != "streams"}, indent=2))
    if a.out:
        Path(a.out).write_text(json.dumps(d, indent=2) + "\n")
    return 0 if len(ok) == a.streams else 1


if __name__ == "__main__":
    sys.exit(main())
