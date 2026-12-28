"""Where the table dictionaries of sample_AC1027 come from, and what refuses its DXF copy."""
import json, pathlib, subprocess, sys
exe, root = sys.argv[1], pathlib.Path(sys.argv[2]).resolve()

def cli(*args):
    r = subprocess.run([exe, *args], cwd=root, capture_output=True, text=True)
    try: return json.loads(r.stdout)
    except ValueError: return {"failed": r.returncode, "out": r.stdout[-600:], "err": r.stderr[-600:]}

def records(path):
    lines = path.read_text("utf-8", "replace").splitlines()
    pairs = [(lines[i].strip(), lines[i + 1].strip()) for i in range(0, len(lines) - 1, 2)]
    out, start = {}, 0
    for i, (g, v) in enumerate(pairs + [("0", "END")]):
        if g == "0":
            rec = pairs[start:i]
            h = next((v for g, v in rec[:6] if g in ("5", "105")), None)
            if h: out[h] = rec
            start = i
    seed = next((pairs[i + 1][1] for i, p in enumerate(pairs) if p == ("9", "$HANDSEED")), None)
    return out, seed

base, seed = records(root / "base.dxf")
show = lambda h: " ".join("%s=%s" % (g, v[:60]) for g, v in base.get(h, [])[:40])
print("== AutoCAD DXF $HANDSEED", seed, "highest handle", "%X" % max(int(h, 16) for h in base))
for h in ("528", "A35"):
    d = next((v for g, v in base[h] if g == "360"), None)
    print("== dictionary of", h, d, "|", show(d))
    for g, v in base.get(d, []):
        if g in ("350", "360"): print("     ->", v, "|", show(v))
for h in ("433", "434", "435"): print("==", h, show(h))
snap = cli("query", "in.dwg", "--dependencies", "2C7", "--json")["snapshot_version"]
for name, h, t, d in (("move", "2C7", "LINE", [100, 0]), ("block", "783", "INSERT", [0, 5])):
    (root / (name + ".json")).write_text(json.dumps({"snapshot_version": snap, "operations": [{"op": "move", "handle_hex": h, "etype": t, "delta": d}]}))
    r = cli("annotate", "in.dwg", "--edit", name + ".json", "-o", name + ".dwg", "--json")
    print("== edit", name, d, r.get("ok"), json.dumps(r.get("impact", r).get("details", r))[:700])
print("== DXF copy:", json.dumps(cli("eval", "--workspace", str(root), "--json", "--code", 'return cad.open("in.dwg").saveAs("same%s.dxf")' % sys.argv[3]))[:260])
