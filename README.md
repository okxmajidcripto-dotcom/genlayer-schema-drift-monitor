# SchemaDriftMonitor — consensus-pinned API schema checks on GenLayer

Agents and scripts break silently when a public API renames a field or
changes a type (`id: int -> str`). A single off-chain monitor is one
machine's word, and value-based checks cannot reach validator consensus
because values move between fetches.

This Intelligent Contract pins only the **shape** of a JSON endpoint:

1. `register_monitor(name, url, expected_json)` stores a schema as
   `{"dot.path": "type"}` (`str/int/float/number/bool/list/dict/null`,
   max 64 paths, https only). Registration is deterministic and validated.
2. `check(index)` fetches the endpoint in a non-deterministic block
   (`gl.nondet.web.get`), walks each pinned path, and builds a canonical
   report: paths sorted, **values discarded**, only `MISSING` / actual
   type kept.
3. Because values are discarded, validators fetching seconds apart
   produce byte-identical reports, so consensus uses **strict equality**
   (`gl.eq_principle.strict_eq`) — no LLM, no prompt, nothing to
   jailbreak. The endpoint body is parsed as data only.
4. `OK` / `DRIFT` / `UNREACHABLE` plus the exact per-path diff is
   appended to on-chain history anyone can audit
   (`get_counts`, `get_history`, `get_latest`, `get_monitor`).

Edge cases handled: `bool` is not `int` (Python subclass trap),
`number` accepts int or float, list indices in paths (`results.0.id`),
missing paths, unreachable/non-JSON endpoints, bad schemas rejected at
registration.

**Honest limits:** public unauthenticated JSON GET endpoints only; it
checks shape, not value correctness; an endpoint that flaps during the
consensus window can fail strict equality and must be re-checked. No
payable methods, holds no funds.

## Live proof — Studionet, 19 Dec 2026 (WIB)

Contract: `0x207c5f9299CecB23403c7829bd46ea67Aec87CcC`
(https://explorer-studio.genlayer.com/address/0x207c5f9299CecB23403c7829bd46ea67Aec87CcC)

All transactions decided/accepted, MAJORITY_AGREE, FINISHED_WITH_RETURN:

- Deploy 14:57:27 — `0xa29732615942d4b8c9f2f464c39627f1820a13837908803b3901515206b127fd`
- Register monitor 0 (real schema of GenLayer's own
  `https://portal-admin.genlayer.foundation/api/v1/glp/seasons/`) 14:57:43 —
  `0xfcb4b334befff9ba39ddb9edafe1106cb2ae5f7585698cd68b61c484b781102d`
- Register monitor 1 (deliberately wrong schema, as a control) 14:57:59 —
  `0x96a46ec7bcadfa47df354e11654ffbc2b1f0ea6d6ba0c8b6fead77a5c024f499`
- `check(0)` 14:58:08 → **OK** —
  `0x9418f8c6e4dd007a3210045e28e747895e057ec456894c26c4d9c2f7d0d41d95`
- `check(1)` 14:58:23 → **DRIFT|results.0.id:str->int;results.0.token_price:MISSING(expected float)** —
  `0x1be16bdd5274679ae40491297922b9f13d3ec003b22314387d7593e8ea4bbd53`

Read back after: `get_counts() = {"checks": 2, "monitors": 2}`, both
history entries readable. It passes a true schema and names the exact
diff on a wrong one — not a rubber stamp.

## Tests

`python3 tests/test_logic.py` — pure schema logic, no network: value
independence, bool-vs-int, number, missing paths, canonical ordering.

## v2 (22 Dec 2026) - steward feedback fix
Mismatches are now structured JSON records {"path","expected","actual"},
sorted by path, serialized with json.dumps(sort_keys=True,
separators=(",", ":")). The encoding is injective (paths containing
':' ';' '->' cannot collide), is what strict_eq compares, and is stored
on-chain. Deployed Studionet: 0x9E4a7eCeC92720b86562A5a8B8D3dE9325D5863b
deploy tx 0xb1b85c76f11d18c5566d389976da716911dff9c905cecd5f2c3cfb50899995c3,
check tx 0x2c4b50416276887d77efd75c419b57a9def76ccadd64c661814da047a01ad0e6
stored report {"mismatches":[{"actual":"MISSING","expected":"str","path":"a"},...],"status":"DRIFT"}.
