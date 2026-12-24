import json, pathlib, shutil, subprocess, sys, tempfile
exe, folder = sys.argv[1], pathlib.Path(sys.argv[2])
def cli(cwd, *args):
    r = subprocess.run([exe, *args], cwd=cwd, capture_output=True, text=True)
    try: return json.loads(r.stdout)
    except ValueError: return {"error": (r.stdout + r.stderr)[-400:]}
def loops(cwd, name):
    rows, offset = [], 0
    while True:
        q = cli(cwd, "query", name, "--layout", "Model", "--no-rotate", "--type", "HATCH", "--include-points", "--limit", "500", "--offset", str(offset), "--json")
        if "error" in q: print("   query", name, str(q)[:300]); return rows
        page = q["entities"]; rows += page; offset += len(page)
        if len(page) < 500: return rows
def areas(row): return [(l["role"], l["area"]) for l in (row.get("hatch") or {}).get("boundary_loops", [])]
for f in sorted(folder.glob("*.dwg")):
    with tempfile.TemporaryDirectory() as t:
        (pathlib.Path(t) / ".git").mkdir()
        shutil.copy(f, pathlib.Path(t) / "in.dwg")
        out = cli(t, "eval", "--file", str(pathlib.Path("check/again.js").resolve()), "--workspace", t, "--max-instructions", "200000000")
        res = out.get("result")
        if not isinstance(res, dict): print("===", f.name, str(out)[:400]); continue
        same = diff = missing = 0
        if res["good"]:
            source = {r.get("handle_hex", "").upper(): areas(r) for r in loops(t, "in.dwg") if not r.get("block_path")}
            for h, i in zip(res["good"], res["index"]):
                row = (loops(t, "one_%d.dxf" % i) or [{}])[0]
                a, b = source.get(h.upper()), areas(row)
                if not a: missing += 1
                elif [x[0] for x in a] == [x[0] for x in b] and all(abs(x[1] - y[1]) <= 1e-6 * max(1, abs(x[1])) for x, y in zip(a, b)): same += 1
                else:
                    diff += 1
                    if diff < 4: print("   differs", h, a[:4], b[:4])
        print("===", f.name, "hatches", res["hatches"], "as edges", res["as_edges"], "drawn again", len(res["good"]), "same loops", same, "different", diff, "not compared", missing, "errors", res["errors"], "skipped", res["loss"]["skipped_by_type"], flush=True)
