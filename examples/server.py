"""Synthetic API with an optional incompatible release."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json


def server(port, broken=False):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/inventory":
                self.send_error(404)
                return
            body = {"items": [{"sku": "SYNTHETIC-002", "quantity": "2" if broken else 2}],
                    "next": None, "operatorEmail": "demo@example.test"}
            raw = json.dumps(body).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, *_args):
            pass

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--broken", action="store_true")
    args = parser.parse_args()
    with server(args.port, args.broken) as app:
        print(f"Serving test responses on 127.0.0.1:{app.server_port}", flush=True)
        try:
            app.serve_forever()
        except KeyboardInterrupt:
            pass
