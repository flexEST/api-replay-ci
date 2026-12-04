import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from examples.server import server
from replay import case_list, check, schema, validate_contract

ROOT = Path(__file__).resolve().parents[1]


class Contracts(unittest.TestCase):
    def test_values_and_sensitive_keys_removed(self):
        spec = schema({"token": "t", "profile": {"fullName": "sample", "age": 25}})
        self.assertEqual(spec, {"type": "object", "fields": {"profile": {
            "type": "object", "fields": {"age": {"type": "integer"}}
        }}})

    def test_contract_paths(self):
        for path in ["//host/x", "/bad?secret=x", "/hello%20world", "/../../x", "/api/123"]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                case_list([{"path": path, "status": 200}])

    def test_reject_redirect_contract(self):
        with self.assertRaises(ValueError):
            case_list([{"path": "/ok", "status": 302}])

    def test_validation_rejects_unknown_type(self):
        with self.assertRaises(ValueError):
            validate_contract({"type": "invalid"})

    def test_bool_not_integer(self):
        spec = schema({"count": 1})
        self.assertEqual(list(check({"count": True}, spec)), ["$.count: expected integer"])

    def test_allow_additive_fields(self):
        self.assertEqual(list(check({"count": 2, "extra": True}, schema({"count": 1}))), [])

    def test_missing_field(self):
        self.assertEqual(list(check({}, schema({"count": 1}))), ["$.count: missing"])

    def test_heterogeneous_arrays_check_only_container_type(self):
        self.assertEqual(schema([1, "two"]), {"type": "array"})

    def test_equal_array_models_check_every_item(self):
        self.assertEqual(list(check([1, False], schema([2, 3]))), ["$[1]: expected integer"])

    def test_actual_cli_detects_regression(self):
        def command(*args):
            return subprocess.run([sys.executable, "replay.py", *map(str, args)], cwd=ROOT,
                                  capture_output=True, text=True, timeout=10)
        with TemporaryDirectory() as temp:
            output = Path(temp) / "contract.json"
            result = command("sanitize", "examples/samples.json", output)
            self.assertEqual(result.returncode, 0, result.stderr)
            raw = output.read_text()
            for hidden in ("synthetic-value", "SYNTHETIC-001", "operatorEmail", "example@example.test"):
                self.assertNotIn(hidden, raw)
            self.assertEqual(len(json.loads(raw)), 1)
            self.assertEqual(command("sanitize", "examples/samples.json", output).returncode, 2)
            for broken in (False, True):
                with self.subTest(broken=broken), server(0, broken) as app:
                    thread = Thread(target=app.serve_forever, daemon=True)
                    thread.start()
                    try:
                        test = command("replay", output, "--port", app.server_port)
                        self.assertEqual(test.returncode, int(broken), test.stderr)
                        self.assertIn("expected integer" if broken else "1/1 passed", test.stdout)
                    finally:
                        app.shutdown()
                        thread.join(timeout=3)
