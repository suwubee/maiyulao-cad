import json, pathlib, shutil, subprocess, sys, tempfile
exe, root = sys.argv[1], pathlib.Path(sys.argv[2]).resolve()
def cli(cwd, *args):
    r = subprocess.run([exe, *args], cwd=cwd, capture_output=True, text=True)
    try: return json.loads(r.stdout)
    except ValueError: return {"error": (r.stdout + r.stderr)[-400:]}
count = {}
def one(label, f, text=None):
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t); (t / ".git").mkdir()
        src = "in" + f.suffix.lower()
        if text is None: shutil.copy(f, t / src)
        else: (t / src).write_text(text, encoding="utf-8")
        res = []
        for out in ("dxf", "dwg"):
            v = cli(t, "eval", "--code", 'return cad.open("%s").saveAs("save.%s").ok;' % (src, out), "--workspace", str(t), "--json")
            ok = v.get("result") is True
            d = cli(t, "diff", src, "save." + out, "--json").get("total_changes") if ok else None
            res.append("saveAs %s: %s" % (out, "ok, diff %s" % d if ok else "FAILED " + str(v.get("message") or v)[:150]))
            count["saveAs " + out, ok] = count.get(("saveAs " + out, ok), 0) + 1
            v = cli(t, "annotate", src, "-o", "note." + out, "--note", "0,0,CHECK", "--json")
            ok = v.get("ok") is True and "error_code" not in v
            res.append("annotate %s: %s" % (out, "ok %s" % (v.get("write_warnings") or "") if ok else "REFUSED " + str(v.get("message") or v)[:230]))
            count["annotate " + out, ok] = count.get(("annotate " + out, ok), 0) + 1
        print("===", label); [print("    ", r) for r in res]; sys.stdout.flush()
for f in sorted((root / "public_dwgs").glob("*.dwg")) + [root / "synthetic_parity_ac1032.dwg"] + sorted(root.rglob("*.dxf")): one(f.name, f)
print("COUNTS", {" ".join((k[0], "ok" if k[1] else "failed")): n for k, n in sorted(count.items())})
b = root / "takeoff_bench" / "01_dimlfac10_unitless.dxf"
s = b.read_text(encoding="utf-8")
one("layer of the entities in lower case", b, s.replace("  8\nTEXT\n", "  8\ntext\n"))
one("layer linetypes in upper case", b, s.replace("  6\nContinuous\n", "  6\nCONTINUOUS\n"))
one("aligned text without its use", b, s)
