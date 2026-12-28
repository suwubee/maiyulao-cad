"""The listed objects as LibreDWG reads them."""
import json, pathlib, sys
root = pathlib.Path(sys.argv[1])
docs = {}
for name in ("in", "move", "block"):
    f = root / (name + ".json.libre")
    if not f.exists(): print("no", f); continue
    d = json.loads(f.read_text("utf-8", "replace"), strict=False)
    docs[name] = {o["handle"][-1]: o for o in d.get("OBJECTS", []) if isinstance(o.get("handle"), list)}
    print("==", name, len(docs[name]))
for h in (0x2C7, 0x783, 0x528, 0xA35):
    for name, objs in docs.items():
        print("==", name, "%X" % h, json.dumps(objs.get(h))[:1500])
base = docs.get("in", {})
for name, objs in docs.items():
    if name == "in": continue
    for h in sorted(set(base) | set(objs)):
        a, b = base.get(h), objs.get(h)
        if a is None or b is None: print("only in", name if a is None else "in", "%X" % h, (a or b).get("entity") or (a or b).get("object")); continue
        diff = [k for k in sorted(set(a) | set(b)) if k not in ("index", "size", "bitsize", "address") and a.get(k) != b.get(k)]
        if diff: print(name, "%X" % h, a.get("entity") or a.get("object"), {k: (json.dumps(a.get(k))[:120], json.dumps(b.get(k))[:120]) for k in diff[:6]})
