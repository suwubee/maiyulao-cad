"""Lengths of the splines in the public samples: each DWG next to AutoCAD's DXF of the same drawing."""
import json, pathlib, subprocess, sys, urllib.request
old, new, root = sys.argv[1], sys.argv[2], pathlib.Path(sys.argv[3])
base = "https://raw.githubusercontent.com/DomCR/ACadSharp/master/samples/"
def rows(exe, name):
    code = 'return cad.query("%s", {type: "SPLINE", limit: 200}).entities' % name
    r = subprocess.run([exe, "eval", "--workspace", str(root), "--json", "--code", code], capture_output=True, text=True)
    try: d = json.loads(r.stdout)
    except ValueError: return {"failed": r.stdout[-200:] + r.stderr[-200:]}
    out = d.get("result") if isinstance(d, dict) else d
    if not isinstance(out, list): return {"failed": json.dumps(d)[:300]}
    return {e.get("handle_hex") or e.get("handle"): e for e in out}
first = True
for v in ("AC1014", "AC1015", "AC1018", "AC1021", "AC1024", "AC1027", "AC1032"):
    names = []
    for remote, local in (("sample_%s.dwg" % v, v + ".dwg"), ("sample_%s_ascii.dxf" % v, v + ".dxf")):
        try: urllib.request.urlretrieve(base + remote, root / local); names.append(local)
        except OSError as e: print(v, remote, e)
    if len(names) < 2: continue
    a, b, c = rows(old, names[0]), rows(new, names[0]), rows(new, names[1])
    if first: first = False; print("row:", json.dumps(next(iter(b.values()), None))[:900])
    if "failed" in a or "failed" in b or "failed" in c: print(v, "failed", str(a)[:300], str(c)[:300]); continue
    for h in sorted(set(a) | set(b) | set(c)):
        num = lambda t: {k: t[h][k] for k in ("length", "length_xy", "bbox") if h in t and k in t[h]}
        print(v, h, "| before", num(a), "| after", num(b), "| AutoCAD's DXF", num(c))
