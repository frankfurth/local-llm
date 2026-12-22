"""Schein-Server für die Tests: nimmt POST /v1/systemone an und antwortet mit einer Funktion."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class ScheinServer:
    """`antwort(body: dict) -> (status, dict)` bestimmt die Antwort; `anfragen` sammelt Pfad und Body."""

    def __init__(self, antwort):
        self.antwort = antwort
        self.anfragen = []
        schein = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                laenge = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(laenge) or b"{}")
                schein.anfragen.append({"pfad": self.path, "body": body,
                                        "auth": self.headers.get("Authorization")})
                status, daten = schein.antwort(body)
                roh = json.dumps(daten).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(roh)))
                self.end_headers()
                self.wfile.write(roh)

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()
