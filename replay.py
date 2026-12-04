"""Convert local JSON response samples to type-only contracts and replay them."""
import argparse
import http.client
from itertools import islice
import json
import pathlib
import re
import sys

MAX_BYTES = 1024 * 1024
MAX_CASES = 100
MAX_KEYS = 256
MAX_DEPTH = 20
ENDPOINT = re.compile(r"/(?:[a-zA-Z][a-zA-Z0-9_-]*(?:/[a-zA-Z][a-zA-Z0-9_-]*)*)?")
FIELD = re.compile(r"[a-zA-Z_][a-zA-Z0-9_-]{0,99}")
SENSITIVE = {"authorization", "token", "secret", "apikey", "password", "cookie",
             "email", "phone", "ssn", "address", "username", "session", "credential", "name"}


def load_file(filename):
    with pathlib.Path(filename).open("rb") as f:
        data = f.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("JSON file exceeds 1 MiB")
    return json.loads(data)


def sensitive(key):
    normalized = re.sub(r"[^a-z]", "", key.casefold())
    return any(word in normalized for word in SENSITIVE)


def schema(value, depth=0):
    if depth > MAX_DEPTH:
        raise ValueError("response nesting too deep")
    if isinstance(value, dict):
        if len(value) > MAX_KEYS:
            raise ValueError("response object has too many fields")
        return {"type": "object", "fields": {
            key: schema(item, depth + 1) for key, item in value.items()
            if FIELD.fullmatch(key) and not sensitive(key)
        }}
    if isinstance(value, list):
        # Use a structural contract only when every sample item agrees.
        variants = {json.dumps(schema(item, depth + 1), sort_keys=True) for item in value}
        result = {"type": "array"}
        if len(variants) == 1:
            result["items"] = json.loads(next(iter(variants)))
        return result
    mapping = {str: "string", int: "integer", float: "number", bool: "boolean", type(None): "null"}
    return {"type": mapping[type(value)]}


def check(node, expected, location="$"):
    kind = expected["type"]
    types = {"object": dict, "array": list, "string": str, "integer": int,
             "number": (int, float), "boolean": bool, "null": type(None)}
    cls = types[kind]
    if type(node) not in (cls if isinstance(cls, tuple) else (cls,)):
        yield f"{location}: expected {kind}"
        return
    if kind == "object":
        for field, spec in expected["fields"].items():
            if field not in node:
                yield f"{location}.{field}: missing"
            else:
                yield from check(node[field], spec, f"{location}.{field}")
    if kind == "array" and "items" in expected:
        for index, value in enumerate(node):
            yield from check(value, expected["items"], f"{location}[{index}]")


def case_list(value):
    if not isinstance(value, list) or not (1 <= len(value) <= MAX_CASES):
        raise ValueError("expected 1–100 cases in a JSON array")
    seen = set()
    for case in value:
        if not isinstance(case, dict):
            raise ValueError("each case must be an object")
        path = case.get("path")
        code = case.get("status")
        if (not isinstance(path, str) or len(path) > 200 or not ENDPOINT.fullmatch(path)
                or path in seen):
            raise ValueError("invalid or duplicate path; use simple unique relative routes only")
        if type(code) is not int or not (200 <= code <= 599) or 300 <= code < 400:
            raise ValueError("expected non-redirect HTTP status 200–599")
        seen.add(path)
    return value


def sanitize(filename, output):
    samples = case_list(load_file(filename))
    contracts = [{"path": sample["path"], "status": sample["status"],
                  "schema": schema(sample["response"])} for sample in samples]
    with pathlib.Path(output).open("x", encoding="utf-8") as f:
        json.dump(contracts, f, indent=2, sort_keys=True)
        f.write("\n")
    print(f"Wrote {len(contracts)} contract(s). Review route and field names before sharing.")


def validate_contract(contract, depth=0):
    if depth > MAX_DEPTH or not isinstance(contract, dict):
        raise ValueError("invalid schema")
    kind = contract.get("type")
    if kind == "object" and contract.keys() == {"type", "fields"}:
        fields = contract["fields"]
        if not isinstance(fields, dict) or len(fields) > MAX_KEYS:
            raise ValueError("invalid schema")
        for key, child in fields.items():
            if not FIELD.fullmatch(key) or sensitive(key):
                raise ValueError("invalid schema field")
            validate_contract(child, depth + 1)
        return
    if kind == "array" and set(contract) <= {"type", "items"}:
        if "items" in contract:
            validate_contract(contract["items"], depth + 1)
        return
    if kind in ("string", "integer", "number", "boolean", "null") and set(contract) == {"type"}:
        return
    raise ValueError("invalid schema")


def replay(filename, port):
    cases = case_list(load_file(filename))
    for case in cases:
        validate_contract(case.get("schema"))
    failures = 0
    for case in cases:
        path = case["path"]
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
        try:
            conn.request("GET", path, headers={"Accept": "application/json"})
            response = conn.getresponse()
            if response.status != case["status"]:
                errors = [f"expected HTTP {case['status']}; got {response.status}"]
            elif not re.fullmatch(r"application/(?:json|[a-z0-9.+-]+\+json)",
                                  response.getheader("Content-Type", "").split(";")[0].strip().lower()):
                errors = ["expected JSON content type"]
            else:
                payload = response.read(MAX_BYTES + 1)
                if len(payload) > MAX_BYTES:
                    errors = ["response exceeds 1 MiB"]
                else:
                    errors = list(islice(check(json.loads(payload), case["schema"]), 10))
        except (OSError, ValueError, http.client.HTTPException, RecursionError):
            # Avoid including exception details that could contain fixture data.
            errors = ["test service unavailable or response unreadable"]
        finally:
            conn.close()
        if errors:
            failures += 1
            print(f"FAIL {path}: " + "; ".join(errors[:10]))
        else:
            print(f"PASS {path}")
    print(f"{len(cases) - failures}/{len(cases)} passed")
    return int(bool(failures))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    convert = commands.add_parser("sanitize", help="export response types without values")
    convert.add_argument("samples")
    convert.add_argument("output")
    test = commands.add_parser("replay", help="check read-only routes on a loopback test server")
    test.add_argument("contracts")
    test.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    if args.mode == "replay" and not 1 <= args.port <= 65535:
        parser.error("port must be 1–65535")
    try:
        if args.mode == "sanitize":
            sanitize(args.samples, args.output)
            return 0
        return replay(args.contracts, args.port)
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        print("Invalid input or output path. Check the fixture format and use a new output file.", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
