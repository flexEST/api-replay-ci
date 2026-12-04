# API Replay CI

Catch breaking JSON response changes with a safe, versionable contract generated from a first-party test sample. For example, the included inventory API changes `quantity` from an integer to a string: the replay reports the field and exits nonzero even though the endpoint still returns HTTP 200.

## Run the demo

Requires Python 3.10+, no packages. Run both the happy path and the intentional regression with `python3 examples/ci_demo.py`. Or run the steps by hand from the repo root:

```sh
python3 replay.py sanitize examples/samples.json /tmp/inventory-contract.json
python3 examples/server.py
```

In another terminal:

```sh
python3 replay.py replay /tmp/inventory-contract.json
```

Stop the server and restart with `python3 examples/server.py --broken`. Replay again and expect:

```
FAIL /inventory: $.items[0].quantity: expected integer
0/1 passed
```

The sanitizer refuses to overwrite an existing output. Use a fresh path for a new snapshot.

## Use it in CI

Start your own test app on **127.0.0.1**, wait until it is ready, and run `python3 replay.py replay contracts.json --port <port>`. Exit codes: 0 = pass, 1 = regression/unreachable test app, 2 = malformed input. Keep a known-good baseline in version control and deliberately review contract updates.

Export synthetic or scrubbed first-party test responses as objects with `path`, `status`, and `response` (parsed JSON). Additional sample keys are ignored. Contracts keep route names, HTTP status, JSON field names, and JSON value types, never response values, headers, or bodies. Field-name heuristics omit common sensitive keys, but **route and field names can themselves contain identifying information**; review both before sharing. Do not supply live production traffic, and keep raw samples out of version control. There is no proxy or recorder; import test samples produced by your own fixtures.

Replay is limited to GET against an explicit IPv4 loopback port. No credentials, redirects, query strings, or external hosts. Use it only with the isolated test app you control. Added fields are compatible; missing expected fields and type changes fail. A homogeneous nonempty array sample checks each observed item against the sampled shape; empty or mixed arrays check only the container. This is a lightweight sample contract, not a validator for business rules, cardinality, or every possible optional response variant.

```sh
python3 -m unittest discover -s tests -v
```
