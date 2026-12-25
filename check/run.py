import json, pathlib, shutil, subprocess, sys, tempfile
exe, root = sys.argv[1], pathlib.Path(sys.argv[2]).resolve()
def cli(cwd, *args):
    r = subprocess.run([exe, *args], cwd=cwd, capture_output=True, text=True)
    try: return json.loads(r.stdout)
    except ValueError: return {"error": (r.stdout + r.stderr)[-400:]}
def save(t, a, b, opts="{}"):
    (pathlib.Path(t) / "s.js").write_text('return cad.open("%s").saveAs("%s", %s);' % (a, b, opts))
    v = cli(t, "eval", "--file", "s.js", "--workspace", t)
    r = v.get("result")
    ok = isinstance(r, dict) and r.get("ok")
    print("  ", a, "->", b, opts, ("ok " + str(r.get("write_mode"))) if ok else "FAILED " + str(v.get("message") or v)[:360], flush=True)
    return ok
def one(f):
    with tempfile.TemporaryDirectory() as t:
        (pathlib.Path(t) / ".git").mkdir()
        src = "in" + f.suffix.lower(); shutil.copy(f, pathlib.Path(t) / src)
        print("===", f.name, flush=True)
        save(t, src, "out.dxf"); save(t, src, "copy.dwg"); save(t, src, "re.dwg", "{reencode: true}")
for f in sorted((root / "public_dwgs").glob("*.dwg")) + [root / "synthetic_parity_ac1032.dwg", root / "torture_master.dxf"]: one(f)
