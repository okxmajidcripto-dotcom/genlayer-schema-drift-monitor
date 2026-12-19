# { "Depends": "py-genlayer:1jb45aa8ynh2a9c9xn3b7qqh8sm5q93hwfp7jqmwsfhh8jpz09h6" }
"""SchemaDriftMonitor - consensus-pinned API schema checks, no LLM.

Agents and scripts break silently when a public API renames a field or
changes a type (id: int -> str). A single off-chain monitor is one
machine's word, and value-based checks cannot reach validator consensus
because values move between fetches.

This contract pins only the *shape* of a JSON endpoint:

1. register_monitor(name, url, expected_json) stores a schema as
   {"dot.path": "type", ...} with types str/int/float/number/bool/
   list/dict/null. Registration is deterministic and validated.
2. check(index) fetches the endpoint in a non-deterministic block,
   walks each pinned path, and builds a canonical report: paths sorted,
   values discarded, only MISSING / actual type kept.
3. Because values are discarded, honest validators fetching seconds
   apart produce byte-identical reports, so consensus uses strict
   equality (gl.eq_principle.strict_eq) - no LLM, no prompt, nothing
   to jailbreak. The endpoint body is parsed as data only.
4. Status OK / DRIFT / UNREACHABLE plus the exact per-path diff is
   appended to on-chain history anyone can audit.

Limits, stated plainly: public unauthenticated JSON GET endpoints only;
it checks shape, not value correctness; an endpoint that flaps during
the consensus window can fail strict equality and must be re-checked.
No payable methods, holds no funds.
"""
from genlayer import *
import json

TYPES = ("str", "int", "float", "number", "bool", "list", "dict", "null")


def _type_of(value):
    if value is None:
        return "null"
    if isinstance(value, bool):  # before int: bool is an int subclass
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
    """Canonical, value-free diff. Same shape in -> same bytes out."""
    diffs = []
    for path in sorted(expected):
        want = expected[path]
        value, found = _lookup(data, path)
        if not found:
            diffs.append(path + ":MISSING(expected " + want + ")")
            continue
        got = _type_of(value)
        ok = got == want or (want == "number" and got in ("int", "float"))
        if not ok:
            diffs.append(path + ":" + want + "->" + got)
    return ("DRIFT|" + ";".join(diffs)) if diffs else "OK"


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
                return "UNREACHABLE"
            return _report(data, expected)

        result = gl.eq_principle.strict_eq(fetch_and_diff)
        entry = json.dumps(
            {"monitor": i, "name": monitor["name"], "url": url,
             "status": result.split("|")[0], "report": result,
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
