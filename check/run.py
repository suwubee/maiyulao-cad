"""Objects that a drawing has only before or only after it is saved as DXF."""
import json, pathlib, shutil, subprocess, sys, tempfile
exe, root = sys.argv[1], pathlib.Path(sys.argv[2]).resolve()
CODE = """
const saved = cad.open("in.dwg").saveAs("save.dxf").ok;
const list = (f) => cad.query(f, {limit: 0}).entities;
const a = list("in.dwg"), b = list("save.dxf");
const ids = (l) => new Set(l.map(e => e.handle));
const A = ids(a), B = ids(b);
return {saved, before: a.length, after: b.length, gone: a.filter(e => !B.has(e.handle)).slice(0, 5), added: b.filter(e => !A.has(e.handle)).slice(0, 5)};
"""
for f in sorted((root / "public_dwgs").glob("*.dwg")):
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t); (t / ".git").mkdir(); shutil.copy(f, t / "in.dwg")
        r = subprocess.run([exe, "eval", "--code", CODE, "--workspace", str(t), "--json"], cwd=t, capture_output=True, text=True)
        try: v = json.loads(r.stdout)
        except ValueError: v = {"message": r.stdout[-300:]}
        print("==", f.name, json.dumps(v.get("result") or v.get("message") or v)[:1500], flush=True)
