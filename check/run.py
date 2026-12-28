"""What an edit of LINE 2C7 and INSERT 783 changes in sample_AC1027.dwg."""
import json, pathlib, subprocess, sys
exe, root = sys.argv[1], pathlib.Path(sys.argv[2]).resolve()
src = root / "in.dwg"
HANDLES = ["2C7", "783", "528", "A35"]

def cli(*args):
    r = subprocess.run([exe, *args], cwd=root, capture_output=True, text=True)
    try:
        return json.loads(r.stdout)
    except ValueError:
        return {"failed": r.returncode, "out": r.stdout[-600:], "err": r.stderr[-600:]}

def records(path):
    """DXF records of the listed handles, as (group, value) pairs."""
    lines = path.read_text("utf-8", "replace").splitlines()
    pairs = [(lines[i].strip(), lines[i + 1].strip()) for i in range(0, len(lines) - 1, 2)]
    out, start = {}, 0
    for i, (g, v) in enumerate(pairs + [("0", "END")]):
        if g == "0":
            rec = pairs[start:i]
            h = next((v for g, v in rec[:6] if g in ("5", "105")), None)
            if h: out[h] = rec
            start = i
    return out

base = records(root / "base.dxf")
for h in HANDLES:
    print("== AutoCAD DXF", h, len(base.get(h, [])), " ".join("%s=%s" % p for p in base.get(h, [])[:45]))
print("== who points at 2C7 / 783 in the AutoCAD DXF")
for h in ("2C7", "783"):
    for k, rec in base.items():
        if k != h and any(v == h and g[:1] == "3" and len(g) == 3 for g, v in rec): print("  ", h, "<-", k, rec[0][1])

def raw(path):
    r = cli("eval", "--workspace", str(root), "--json", "--code",
        'return cad.open("%s").rawEntities({include_hidden: true}).filter(e => %s.indexOf(e.handle_hex || e.handle) >= 0)' % (path, json.dumps(HANDLES)))
    return r.get("result", r)

print("== before", json.dumps(raw("in.dwg"))[:3000])
version = {h: cli("query", "in.dwg", "--dependencies", h, "--json") for h in ("2C7", "783")}
for h, v in version.items(): print("== dependencies", h, json.dumps(v)[:2500])
snap = version["2C7"].get("snapshot_version")
OPS = {
    "move": [{"op": "move", "handle_hex": "2C7", "etype": "LINE", "delta": [1.25, -0.75]}],
    "block": [{"op": "move", "handle_hex": "783", "etype": "INSERT", "delta": [1.25, -0.75]}],
}
for name, ops in OPS.items():
    (root / (name + ".json")).write_text(json.dumps({"snapshot_version": snap, "operations": ops}))
    r = cli("annotate", "in.dwg", "--edit", name + ".json", "-o", name + ".dwg", "--json")
    print("== edit", name, json.dumps(r)[:2500])
    print("== after", name, json.dumps(raw(name + ".dwg"))[:3000])
r = cli("eval", "--workspace", str(root), "--json", "--code", 'return cad.open("in.dwg").saveAs("same.dxf")')
print("== our DXF", json.dumps(r)[:300])
ours = records(root / "same.dxf") if (root / "same.dxf").exists() else {}
for h in HANDLES:
    print("== our DXF", h, len(ours.get(h, [])), " ".join("%s=%s" % p for p in ours.get(h, [])[:45]))
