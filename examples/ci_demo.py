"""Integration demo a CI job can run (pass and intentionally broken run)."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from server import server


def run():
    root = Path(__file__).resolve().parents[1]
    with TemporaryDirectory() as temp:
        contract = Path(temp) / "baseline.json"
        subprocess.run([sys.executable, "replay.py", "sanitize", "examples/samples.json",
                        str(contract)], cwd=root, check=True)
        for broken in (False, True):
            print("Checking broken release:" if broken else "Checking baseline release:", flush=True)
            with server(0, broken) as local_api:
                thread = Thread(target=local_api.serve_forever, daemon=True)
                thread.start()
                try:
                    actual = subprocess.run([sys.executable, "replay.py", "replay", str(contract),
                                             "--port", str(local_api.server_port)], cwd=root)
                    if actual.returncode != int(broken):
                        return 1
                finally:
                    local_api.shutdown()
                    thread.join()
    return 0


if __name__ == "__main__":
    sys.exit(run())
