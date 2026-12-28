"""Handles of the drawings as LibreDWG reads them."""
import json, pathlib, sys
root = pathlib.Path(sys.argv[1]); docs = {}
for name in ("in", "move", "block"):
    d = json.loads((root / (name + ".json.libre")).read_text("utf-8", "replace"), strict=False)
    docs[name] = {o["handle"][-1]: o for o in d["OBJECTS"] if isinstance(o.get("handle"), list)}
    print("==", name, "objects", len(docs[name]), "highest handle %X" % max(docs[name]), "HANDSEED", d.get("HEADER", {}).get("HANDSEED"), "tables with a dictionary:", [("%X" % h, 0 if o.get("is_xdic_missing") else 1) for h, o in docs[name].items() if h in (0x528, 0xA35)])
for name in ("move", "block"):
    for h in sorted(set(docs[name]) ^ set(docs["in"])):
        o = docs[name].get(h) or docs["in"][h]
        print("only in", name if h in docs[name] else "in", "%X" % h, json.dumps(o)[:300])
root_dict = docs["move"][12]["items"]
print("new keys:", sorted(set(root_dict) ^ set(docs["in"][12]["items"])))
