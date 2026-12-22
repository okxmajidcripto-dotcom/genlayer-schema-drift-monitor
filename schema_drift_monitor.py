# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }
"""SchemaDriftMonitor v2 - consensus-pinned API schema checks, no LLM.

Fix for steward review of v1: the v1 report joined mismatches into one
string ("path:want->got;..."), which is ambiguous - a pinned path can
itself contain ':' ';' or '->', so two different failing path sets can
produce identical bytes and strict equality would accept a report that
does not bind the exact diff.

v2 encodes every mismatch as a structured JSON record
{"path": ..., "expected": ..., "actual": ...} ("actual": "MISSING" when
absent), sorts records by path, and serializes the whole report with
json.dumps(sort_keys=True, separators=(",", ":")). That encoding is
injective: different mismatch sets always produce different bytes.
The exact encoding is what strict_eq compares and what is stored
on-chain in history/latest.

Otherwise unchanged: register_monitor pins {"dot.path": "type"},
check() fetches in a non-deterministic block, discards values, keeps
only shape. Public unauthenticated JSON GET only, https only, no
payable methods, holds no funds.
"""
from genlayer import *
import json

TYPES = ("str", "int", "float", "number", "bool", "list", "dict", "null")


def _type_of(value):
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, int):
        return "int"
    if isinstance(value, float):
        return "float"
    if isinstance(value, str):
        return "str"
    if isinstance(value, list):
        return "list"
    if isinstance(value, dict):
        return "dict"
    return "unknown"


def _lookup(data, path):
    cur = data
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None, False
    return cur, True


def _report(data, expected):
    """Canonical structured diff. Injective encoding, value-free."""
    mismatches = []
    for path in sorted(expected):
        want = expected[path]
        value, found = _lookup(data, path)
        if not found:
            mismatches.append({"path": path, "expected": want, "actual": "MISSING"})
            continue
        got = _type_of(value)
        ok = got == want or (want == "number" and got in ("int", "float"))
        if not ok:
            mismatches.append({"path": path, "expected": want, "actual": got})
    report = {
        "status": "DRIFT" if mismatches else "OK",
        "mismatches": mismatches,
    }
    return json.dumps(report, sort_keys=True, separators=(",", ":"))


class SchemaDriftMonitor(gl.Contract):
    monitors: DynArray[str]
    history: DynArray[str]
    latest: str

    def __init__(self):
        self.latest = ""

    @gl.public.write
    def register_monitor(self, name: str, url: str, expected_json: str) -> str:
        expected = json.loads(expected_json)
        if not isinstance(expected, dict) or not expected:
            return "REJECTED: schema must be a non-empty JSON object"
        if len(expected) > 64:
            return "REJECTED: at most 64 pinned paths"
        for path, want in expected.items():
            if not isinstance(path, str) or not path or want not in TYPES:
                return "REJECTED: bad path or type: " + str(path)
        if not url.startswith("https://"):
            return "REJECTED: https URLs only"
        record = json.dumps(
            {"name": name, "url": url, "expected": expected,
             "owner": str(gl.message.sender_address)},
            sort_keys=True,
        )
        self.monitors.append(record)
        return str(len(self.monitors) - 1)

    @gl.public.write
    def check(self, index: u256) -> str:
        i = int(index)
        if i < 0 or i >= len(self.monitors):
            return "REJECTED: no such monitor"
        monitor = json.loads(self.monitors[i])
        url = monitor["url"]
        expected = monitor["expected"]

        def fetch_and_diff() -> str:
            try:
                resp = gl.nondet.web.get(url)
                data = json.loads(resp.body.decode("utf-8", errors="ignore"))
            except Exception:
                return json.dumps(
                    {"status": "UNREACHABLE", "mismatches": []},
                    sort_keys=True, separators=(",", ":"),
                )
            return _report(data, expected)

        result = gl.eq_principle.strict_eq(fetch_and_diff)
        parsed = json.loads(result)
        entry = json.dumps(
            {"monitor": i, "name": monitor["name"], "url": url,
             "status": parsed["status"], "report": result,
             "checker": str(gl.message.sender_address)},
            sort_keys=True,
        )
        self.history.append(entry)
        self.latest = entry
        return result

    @gl.public.view
    def get_monitor(self, index: u256) -> str:
        i = int(index)
        return self.monitors[i] if 0 <= i < len(self.monitors) else ""

    @gl.public.view
    def get_history(self, index: u256) -> str:
        i = int(index)
        return self.history[i] if 0 <= i < len(self.history) else ""

    @gl.public.view
    def get_counts(self) -> str:
        return json.dumps({"monitors": len(self.monitors),
                           "checks": len(self.history)}, sort_keys=True)

    @gl.public.view
    def get_latest(self) -> str:
        return self.latest
