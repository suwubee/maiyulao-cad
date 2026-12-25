import json, pathlib, shutil, subprocess, sys, tempfile
exe, root = sys.argv[1], pathlib.Path(sys.argv[2]).resolve()
def cli(cwd, *args):
    r = subprocess.run([exe, *args], cwd=cwd, capture_output=True, text=True)
    try: return json.loads(r.stdout)
    except ValueError: return {"error": (r.stdout + r.stderr)[-400:]}
count = {}
def note(t, src, out):
    v = cli(t, "annotate", src, "-o", out, "--note", "0,0,CHECK", "--json")
    ok = v.get("ok") is True and "error_code" not in v
    return ok, "ok %s" % (v.get("write_warnings") or "") if ok else "REFUSED " + str(v.get("message") or v)[:330]
def one(label, src, text=None, steps=("dwg",)):
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t); (t / ".git").mkdir()
        name = "in" + src.suffix.lower()
        if text is None: shutil.copy(src, t / name)
        else: (t / name).write_text(text, encoding="utf-8")
        res = []
        for n, ext in enumerate(steps):
            out = "s%d.%s" % (n, ext)
            ok, why = note(t, name, out)
            res.append("%s: %s" % (ext, why))
            if not ok: break
            d = cli(t, "diff", name, out, "--json")
            res.append("changes %s" % d.get("total_changes"))
            name = out
        count[" > ".join(steps), ok] = count.get((" > ".join(steps), ok), 0) + 1
        print("===", label, "|", " | ".join(res)); sys.stdout.flush()
for f in sorted((root / "public_dwgs").glob("*.dwg")) + [root / "synthetic_parity_ac1032.dwg"] + sorted(root.rglob("*.dxf")): one(f.name, f)
print("COUNTS", {k[0] + (" ok" if k[1] else " refused"): n for k, n in sorted(count.items())})
b = root / "synthetic_refactor" / "tiny.dxf"
s = b.read_text(encoding="utf-8")
for v in ("AC1009", "AC1012", "AC1014", "AC1015", "AC1018", "AC1021", "AC1024", "AC1027", "AC1032"):
    one("no OBJECTS, " + v, b, s.replace("AC1015", v))
def styles(names, first):
    rec = "".join("  0\nSTYLE\n  5\n%X\n330\n3\n100\nAcDbSymbolTableRecord\n100\nAcDbTextStyleTableRecord\n  2\n%s\n 70\n0\n 40\n0\n 41\n1\n 50\n0\n 71\n0\n 42\n2.5\n  3\ntxt\n  4\n\n" % (first + i, n) for i, n in enumerate(names))
    return "  0\nSECTION\n  2\nTABLES\n  0\nTABLE\n  2\nSTYLE\n  5\n3\n330\n0\n100\nAcDbSymbolTable\n 70\n%d\n%s  0\nENDTAB\n  0\nENDSEC\n" % (len(names), rec)
i = s.index("  0\nSECTION\n  2\nENTITIES")
for label, names, first in (("Standard at 50", ["Standard"], 0x50), ("Standard and 30 others from 10", ["Standard"] + ["S%d" % k for k in range(30)], 0x10), ("30 others and Standard from 10", ["S%d" % k for k in range(30)] + ["Standard"], 0x10)):
    one("text styles, " + label, b, s[:i] + styles(names, first) + s[i:])
one("annotated as DXF first", b, None, ("dxf", "dwg"))
one("annotated twice as DWG", b, None, ("dwg", "dwg"))
one("R2000 DWG, annotated as DXF first", root / "public_dwgs" / "sample_AC1015.dwg", None, ("dxf", "dwg"))
