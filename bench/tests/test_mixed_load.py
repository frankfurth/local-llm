"""Offline tests for bench/mixed_load.py (fake tokenizer and a fake OpenAI-compatible server)."""

import json
import sys
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import mixed_load  # noqa: E402


def fake_tokenize(text):
    return len(text.split())


class FakeEngine:
    """Minimal vLLM-like server. Behaviour of the long request is configurable per test."""

    def __init__(self, long_hold=3.0, metrics_mode="real", early_delta=False):
        self.long_hold = long_hold
        self.metrics_mode = metrics_mode  # "real", "always0", "always1"
        self.early_delta = early_delta
        self.running = 0
        self.lock = threading.Lock()
        self.long_prompts = []
        self.short_requests = 0
        engine = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def _json(self, obj, code=200):
                raw = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                if self.path == "/metrics":
                    with engine.lock:
                        n = {"real": engine.running, "always0": 0, "always1": 1}[engine.metrics_mode]
                    raw = (
                        "# HELP vllm:num_requests_running x\n"
                        f'vllm:num_requests_running{{model_name="m"}} {float(n)}\n'
                    ).encode()
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                else:
                    self._json({}, 404)

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if self.path == "/tokenize":
                    self._json({"count": fake_tokenize(body["prompt"])})
                    return
                if body.get("stream"):
                    engine.long_prompts.append(body["messages"][0]["content"])
                    with engine.lock:
                        engine.running += 1
                    try:
                        self.send_response(200)
                        self.send_header("Content-Type", "text/event-stream")
                        self.send_header("Connection", "close")
                        self.end_headers()
                        delta = {"choices": [{"delta": {"content": "x"}}]}
                        if engine.early_delta:
                            self.wfile.write(f"data: {json.dumps(delta)}\n\n".encode())
                            self.wfile.flush()
                        time.sleep(engine.long_hold)
                        if not engine.early_delta:
                            self.wfile.write(f"data: {json.dumps(delta)}\n\n".encode())
                        self.wfile.write(b"data: [DONE]\n\n")
                        self.wfile.flush()
                    finally:
                        with engine.lock:
                            engine.running -= 1
                    self.close_connection = True
                    return
                engine.short_requests += 1
                answers = {
                    "invoice_line": {"item": "Ethernet cable 5 m", "quantity": 3, "unit_price": 7.9},
                    "weather_class": {"label": "snow"},
                    "meeting": {"date": "2026-03-12", "time": "14:30", "attendees": 4},
                }
                case = body["response_format"]["json_schema"]["name"]
                self._json({"choices": [{"message": {"content": json.dumps(answers[case])},
                                         "finish_reason": "stop"}]})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()


def run(engine, **kw):
    return mixed_load.run_probe(engine.url, "m", None, engine="vllm", long_tokens=500, deadline=30, **kw)


class MixedLoadTest(unittest.TestCase):
    def test_filler_trifft_zieltokenzahl(self):
        text = mixed_load.build_filler(1000, fake_tokenize)
        self.assertLessEqual(abs(fake_tokenize(text) - 1000), 10)

    def test_schema_verletzt_zaehlt_nicht(self):
        row = mixed_load.score_short("meeting", 200, json.dumps({"date": "2026-03-12", "time": "14:30"}), 1.0, 30)
        self.assertTrue(row["valid_json"])
        self.assertFalse(row["schema_ok"])
        self.assertFalse(row["within_deadline"])

    def test_zu_spaet_zaehlt_nicht(self):
        row = mixed_load.score_short("weather_class", 200, json.dumps({"label": "snow"}), 31.0, 30)
        self.assertTrue(row["schema_ok"])
        self.assertFalse(row["within_deadline"])

    def test_check_schema_typen_und_enum(self):
        schema = mixed_load.CASES["invoice_line"]["schema"]
        self.assertTrue(mixed_load.check_schema({"item": "a", "quantity": 3, "unit_price": 7.9}, schema))
        self.assertFalse(mixed_load.check_schema({"item": "a", "quantity": True, "unit_price": 7.9}, schema))
        self.assertFalse(mixed_load.check_schema({"item": "a", "quantity": 3.5, "unit_price": 7.9}, schema))
        weather = mixed_load.CASES["weather_class"]["schema"]
        self.assertFalse(mixed_load.check_schema({"label": "fog"}, weather))
        self.assertFalse(mixed_load.check_schema([], weather))

    def test_end_to_end_gegen_fakeserver(self):
        with FakeEngine(long_hold=3.0) as engine:
            result = run(engine)
        self.assertNotIn("error", result, result)
        self.assertEqual(len(result["short"]), 3)
        self.assertTrue(all(r["within_deadline"] for r in result["short"]), result["short"])
        self.assertEqual({r["case"] for r in result["short"]}, set(mixed_load.CASES))
        self.assertRegex(engine.long_prompts[0], r"^Cold probe [0-9a-f]{32}\n")

    def test_lang_nie_laufend_ergibt_fehler(self):
        with FakeEngine(long_hold=1.0, metrics_mode="always0") as engine:
            result = run(engine, active_wait=5)
        self.assertEqual(result.get("error"), "long_request_not_observed_active")
        self.assertEqual(engine.short_requests, 0)

    def test_lang_zu_frueh_fertig_ergibt_fehler(self):
        with FakeEngine(long_hold=0.2, metrics_mode="always1") as engine:
            result = run(engine)
        self.assertEqual(result.get("error"), "long_completed_before_short_load")
        self.assertEqual(engine.short_requests, 0)

    def test_lang_streamt_schon_ergibt_fehler(self):
        with FakeEngine(long_hold=3.0, metrics_mode="always1", early_delta=True) as engine:
            result = run(engine)
        self.assertEqual(result.get("error"), "long_output_started_before_short_load")
        self.assertEqual(engine.short_requests, 0)


if __name__ == "__main__":
    unittest.main()
