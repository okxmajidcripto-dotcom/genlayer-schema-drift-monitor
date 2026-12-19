"""Off-chain tests for the pure schema logic (genlayer stubbed)."""
import sys, types, importlib.util
g = types.ModuleType("genlayer")
class _D:
    def __getattr__(self, n): return _D()
    def __call__(self, *a, **k): return a[0] if a and callable(a[0]) else _D()
    def __getitem__(self, k): return object
g.gl = _D(); g.DynArray = _D(); g.u256 = int
g.__all__ = ["gl", "DynArray", "u256"]
sys.modules["genlayer"] = g
# gl.Contract must be a real class to subclass
class C: pass
g.gl.Contract = C
spec = importlib.util.spec_from_file_location("m", __file__.rsplit("/tests/",1)[0] + "/schema_drift_monitor.py")
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)

data = {"results": [{"id": 1, "name": "S1", "on": True, "x": None, "p": 1.5}]}
assert m._report(data, {"results":"list","results.0.id":"int","results.0.name":"str","results.0.on":"bool"}) == "OK"
# values are ignored: different values, same shape -> identical report
data2 = {"results": [{"id": 999, "name": "other", "on": False, "x": None, "p": 0.1}]}
assert m._report(data, {"results.0.id":"int"}) == m._report(data2, {"results.0.id":"int"}) == "OK"
# bool is not int; number accepts int/float
assert m._report(data, {"results.0.on":"int"}) == "DRIFT|results.0.on:int->bool"
assert m._report(data, {"results.0.p":"number","results.0.id":"number"}) == "OK"
# missing + type change, sorted canonically
r = m._report(data, {"results.0.price":"float","results.0.id":"str"})
assert r == "DRIFT|results.0.id:str->int;results.0.price:MISSING(expected float)", r
assert m._report(data, {"results.5.id":"int"}).startswith("DRIFT|results.5.id:MISSING")
print("ALL TESTS PASS")
