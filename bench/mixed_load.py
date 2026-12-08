#!/usr/bin/env python3
"""Mixed-load probe: three short JSON requests while a cold long prompt is being prefilled.

Question it answers: does a short, structured request still return in time when the engine is busy
reading a very long prompt it has never seen before? Many interactive clients (form fillers,
classifiers, extractors) have a fixed client timeout, so the metric is "valid answer within the
deadline", not throughput.

Procedure (all steps are checked; a precondition that fails ends the run with an error instead of
a measurement):

1. Build a neutral filler text of --long-tokens tokens, measured with the server's /tokenize.
2. Send the long request (streaming, thinking off) with a unique random prefix, so no prefix cache
   can help.
3. Wait until the engine reports it as running (at most 30 s), else `long_request_not_observed_active`.
4. Pause 0.5 s, then check again: the long request must still be running
   (else `long_completed_before_short_load`) and must not have streamed any output delta yet
   (else `long_output_started_before_short_load`; token counters in /metrics lag and are no proof).
5. Send three short requests in parallel with `response_format: json_schema`, temperature 0,
   thinking off. A short request counts as in time only with HTTP 200, a JSON body that satisfies the
   schema, and a duration <= --deadline.

"Running" comes from the engine itself: vLLM via `vllm:num_requests_running` in /metrics,
TensorFold via the JSON field `requests_running` of GET /health.

Usage:
    # API key, if the server needs one: environment variable API_KEY
    python3 mixed_load.py --base-url http://<HEAD_IP>:8000 --model <MODEL> \
        [--engine vllm|tensorfold] [--long-tokens 90000] [--deadline 30] [--out result.json]
"""

import argparse
import json
import os
import random
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor

THINKING_OFF = {"enable_thinking": False, "thinking": False}

CASES = {
    "invoice_line": {
        "prompt": "Extract the fields from this invoice line: 3 x Ethernet cable 5 m, 7.90 EUR each.",
        "schema": {
            "type": "object",
            "properties": {
                "item": {"type": "string"},
                "quantity": {"type": "integer"},
                "unit_price": {"type": "number"},
            },
            "required": ["item", "quantity", "unit_price"],
        },
    },
    "weather_class": {
        "prompt": "Classify this report: Heavy snowfall expected overnight with temperatures down to minus eight.",
        "schema": {
            "type": "object",
            "properties": {"label": {"type": "string", "enum": ["sunny", "rain", "snow", "storm"]}},
            "required": ["label"],
        },
    },
    "meeting": {
        "prompt": "Extract the meeting: Team sync on 2026-03-12 at 14:30 with four attendees.",
        "schema": {
            "type": "object",
            "properties": {
                "date": {"type": "string"},
                "time": {"type": "string"},
                "attendees": {"type": "integer"},
            },
            "required": ["date", "time", "attendees"],
        },
    },
}

# 200 everyday English words for the neutral filler (fixed list, fixed seed).
WORDS = """
apple table window garden river mountain coffee morning evening chair door kitchen bread water
music paper pencil street city village forest flower summer winter autumn spring cloud rain sun
light shadow house garage bicycle train station ticket market basket orange lemon cheese butter
milk sugar salt pepper plate spoon fork knife glass bottle candle lamp clock picture wall floor
ceiling roof stairs bridge road path field farm horse sheep cow chicken dog cat bird fish boat
harbor island beach sand stone rock hill valley lake pond meadow grass tree leaf branch root seed
fruit vegetable carrot potato tomato onion garlic soup salad dinner lunch breakfast friend
neighbor teacher student school lesson book story letter word sentence page chapter library
museum theater concert song dance game ball team match player coach jacket shirt shoe hat scarf
glove pocket button needle thread blanket pillow bed dream sleep walk run jump swim climb travel
journey map compass north south east west corner square park bench fountain statue tower castle
wheel engine motor signal radio camera phone screen keyboard mouse desk office meeting calendar
week month year hour minute second number color green blue yellow purple silver golden quiet
loud warm cold bright dark
""".split()
assert len(WORDS) == 200, len(WORDS)


def _sentences(seed=0):
    rng = random.Random(seed)
    while True:
        words = [rng.choice(WORDS) for _ in range(12)]
        yield " ".join([words[0].capitalize(), *words[1:]]) + "."


def build_filler(target_tokens, tokenize):
    """Neutral word salad of about target_tokens tokens (within 1 %), measured with tokenize(text)."""
    gen = _sentences()
    pool = [next(gen) for _ in range(100)]
    per_sentence = tokenize(" ".join(pool)) / len(pool)
    n = max(1, round(target_tokens / per_sentence))
    for _ in range(8):
        while len(pool) < n:
            pool.append(next(gen))
        text = " ".join(pool[:n])
        actual = tokenize(text)
        if abs(actual - target_tokens) <= target_tokens * 0.01:
            return text
        n = max(1, n + round((target_tokens - actual) / per_sentence))
    raise RuntimeError(f"filler calibration failed: {actual} tokens for target {target_tokens}")


def check_schema(obj, schema):
    """JSON-schema subset used by the three cases: type, required, properties, enum."""
    kind = schema.get("type")
    if kind == "object":
        if not isinstance(obj, dict):
            return False
        if any(name not in obj for name in schema.get("required", [])):
            return False
        return all(check_schema(obj[k], sub) for k, sub in schema.get("properties", {}).items() if k in obj)
    if kind == "string" and not isinstance(obj, str):
        return False
    if kind == "integer" and (isinstance(obj, bool) or not isinstance(obj, int)):
        return False
    if kind == "number" and (isinstance(obj, bool) or not isinstance(obj, (int, float))):
        return False
    if "enum" in schema and obj not in schema["enum"]:
        return False
    return True


def score_short(case, http, content, seconds, deadline):
    row = {"case": case, "seconds": round(seconds, 3), "http": http, "valid_json": False, "schema_ok": False}
    if http == 200 and content is not None:
        try:
            obj = json.loads(content)
            row["valid_json"] = True
            row["schema_ok"] = check_schema(obj, CASES[case]["schema"])
        except ValueError:
            pass
    row["within_deadline"] = http == 200 and row["schema_ok"] and seconds <= deadline
    return row


class Engine:
    def __init__(self, base_url, key, kind):
        self.root = base_url.rstrip("/")
        if self.root.endswith("/v1"):
            self.root = self.root[:-3]
        self.headers = {"Content-Type": "application/json"}
        if key:
            self.headers["Authorization"] = "Bearer " + key
        self.kind = kind

    def request(self, path, body=None, timeout=600):
        data = json.dumps(body).encode() if body is not None else None
        return urllib.request.urlopen(
            urllib.request.Request(self.root + path, data=data, headers=self.headers), timeout=timeout)

    def tokenize(self, text):
        with self.request("/tokenize", {"prompt": text, "add_special_tokens": False}, 120) as r:
            return json.load(r)["count"]

    def running(self):
        if self.kind == "tensorfold":
            with self.request("/health", timeout=10) as r:
                return float(json.load(r).get("requests_running", 0))
        with self.request("/metrics", timeout=10) as r:
            raw = r.read().decode()
        rows = [float(line.rsplit(" ", 1)[1]) for line in raw.splitlines()
                if line.startswith("vllm:num_requests_running{") or line.startswith("vllm:num_requests_running ")]
        if not rows:
            raise RuntimeError("engine metric vllm:num_requests_running missing")
        return sum(rows)


class LongRequest(threading.Thread):
    """Streams the long request and records when the first output delta and the end arrive."""

    def __init__(self, engine, body):
        super().__init__(daemon=True)
        self.engine, self.body = engine, body
        self.first_delta_at = None
        self.started_at = None
        self.result = {}
        self.finished = threading.Event()

    def run(self):
        self.started_at = time.monotonic()
        try:
            with self.engine.request("/v1/chat/completions", self.body, 900) as r:
                self.result["http"] = r.status
                for raw in r:
                    line = raw.decode("utf-8", "replace").strip()
                    if not line.startswith("data: "):
                        continue
                    if line[6:] == "[DONE]":
                        break
                    try:
                        chunk = json.loads(line[6:])
                    except ValueError:
                        continue
                    for choice in chunk.get("choices") or []:
                        delta = choice.get("delta") or {}
                        if self.first_delta_at is None and (
                                delta.get("content") or delta.get("reasoning") or delta.get("reasoning_content")):
                            self.first_delta_at = time.monotonic()
                        if choice.get("finish_reason"):
                            self.result["finish_reason"] = choice["finish_reason"]
        except urllib.error.HTTPError as e:
            self.result["http"] = e.code
        except Exception as e:  # noqa: BLE001 - the probe reports, it does not crash
            self.result["error"] = type(e).__name__
        self.result["seconds"] = round(time.monotonic() - self.started_at, 3)
        self.finished.set()


def ask_short(engine, model, case, deadline):
    body = {
        "model": model, "temperature": 0, "max_tokens": 200, "chat_template_kwargs": THINKING_OFF,
        "response_format": {"type": "json_schema",
                            "json_schema": {"name": case, "schema": CASES[case]["schema"]}},
        "messages": [{"role": "user", "content": CASES[case]["prompt"]}],
    }
    t0 = time.monotonic()
    http, content = None, None
    try:
        with engine.request("/v1/chat/completions", body, timeout=deadline) as r:
            http = r.status
            content = json.load(r)["choices"][0]["message"].get("content")
    except urllib.error.HTTPError as e:
        http = e.code
    except Exception:  # noqa: BLE001 - timeouts and resets count as "not in time"
        pass
    return score_short(case, http, content, time.monotonic() - t0, deadline)


def run_probe(base_url, model, key, engine="vllm", long_tokens=90000, deadline=30, active_wait=30):
    eng = Engine(base_url, key, engine)
    filler = build_filler(long_tokens, eng.tokenize)
    long_body = {
        "model": model, "temperature": 0, "max_tokens": 400, "stream": True,
        "chat_template_kwargs": THINKING_OFF,
        "messages": [{"role": "user", "content": "Cold probe " + uuid.uuid4().hex + "\n" + filler
                      + "\n\nSummarize the text above in three bullet points."}],
    }
    result = {"engine": engine, "model": model, "long_filler_tokens": long_tokens, "deadline_s": deadline,
              "short_delay_s": 0.5, "short_concurrency": len(CASES)}
    long_req = LongRequest(eng, long_body)
    long_req.start()
    waited_from = time.monotonic()
    while eng.running() < 1:
        if long_req.finished.is_set() or time.monotonic() - waited_from > active_wait:
            result["error"] = "long_request_not_observed_active"
            break
        time.sleep(0.1)
    if "error" not in result:
        result["admission_wait_seconds"] = round(time.monotonic() - waited_from, 3)
        time.sleep(0.5)
        if long_req.finished.is_set() or eng.running() < 1:
            result["error"] = "long_completed_before_short_load"
        elif long_req.first_delta_at is not None:
            result["error"] = "long_output_started_before_short_load"
    if "error" not in result:
        with ThreadPoolExecutor(max_workers=len(CASES)) as pool:
            futures = [pool.submit(ask_short, eng, model, case, deadline) for case in CASES]
            result["short"] = [f.result() for f in futures]
    long_req.finished.wait(900)
    result["long"] = long_req.result
    return result


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--base-url", required=True, help="engine root, e.g. http://<HEAD_IP>:8000 (a trailing /v1 is ok)")
    p.add_argument("--model", required=True)
    p.add_argument("--engine", choices=["vllm", "tensorfold"], default="vllm")
    p.add_argument("--long-tokens", type=int, default=90000)
    p.add_argument("--deadline", type=float, default=30)
    p.add_argument("--out", default=None)
    a = p.parse_args(argv)
    result = run_probe(a.base_url, a.model, os.environ.get("API_KEY"), a.engine, a.long_tokens, a.deadline)
    for row in result.get("short", []):
        print(f"  {row['case']:14s} {row['seconds']:7.2f} s  http={row['http']}  "
              f"schema_ok={row['schema_ok']}  in_time={row['within_deadline']}")
    print(f"  long request: {result['long']}")
    if a.out:
        with open(a.out, "w") as f:
            json.dump(result, f, indent=2)
    if "error" in result:
        print(f"  ERROR: {result['error']}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
