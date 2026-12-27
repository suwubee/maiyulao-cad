"""Objects that a drawing has only before or only after it is saved as DXF."""
import collections, json, pathlib, shutil, subprocess, sys, tempfile
exe, root = sys.argv[1], pathlib.Path(sys.argv[2]).resolve()
def query(t, name):
    r = subprocess.run([exe, "query", name, "--limit", "0", "--json"], cwd=t, capture_output=True, text=True)
    try: return json.loads(r.stdout)["entities"]
    except (ValueError, KeyError): sys.exit("query failed: " + (r.stdout + r.stderr)[-500:])
for f in sorted((root / "public_dwgs").glob("*.dwg")):
    if f.name == "canteen.dwg": continue
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t); (t / ".git").mkdir(); shutil.copy(f, t / "in.dwg")
        r = subprocess.run([exe, "eval", "--code", 'return cad.open("in.dwg").saveAs("save.dxf").ok', "--workspace", str(t), "--json"], cwd=t, capture_output=True, text=True)
        a, b = query(t, "in.dwg"), query(t, "save.dxf")
        print("==", f.name, r.stdout[-60:].strip().replace("\n", " "), len(a), len(b), flush=True)
        if a and "handle_hex" not in a[0]: sys.exit("no handle_hex: " + json.dumps(a[0])[:500])
        A, B = (collections.Counter(e["handle_hex"] for e in l) for l in (a, b))
        for name, diff, src in (("only before", A - B, a), ("only after", B - A, b)):
            print("  ", name, sum(diff.values()), list(diff.items())[:8])
            for h in list(diff)[:3]:
                for e in [e for e in src if e["handle_hex"] == h][:3]: print("      ", json.dumps(e)[:600])
