import json, pathlib, shutil, subprocess, sys, tempfile
exe, root = sys.argv[1], pathlib.Path(sys.argv[2]).resolve()
def script(t, code):
    (t / "s.js").write_text(code, encoding="utf-8")
    try: r = subprocess.run([exe, "eval", "--file", str(t / "s.js"), "--max-instructions", "500000000", "--workspace", str(t), "--json"], cwd=t, capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired: return {"message": "timeout"}
    try: return json.loads(r.stdout)
    except ValueError: return {"message": (r.stdout + r.stderr)[-300:]}
def dxf(colors, name="LINEAR"):
    g = "".join("463\n%s\n%s" % (i, c) for i, c in enumerate(colors))
    pts = "".join(" 10\n%s\n 20\n%s\n" % p for p in [(0, 0), (90, 0), (90, 50), (0, 50)])
    return ("  0\nSECTION\n  2\nHEADER\n  9\n$ACADVER\n  1\nAC1024\n  9\n$INSUNITS\n 70\n4\n  0\nENDSEC\n  0\nSECTION\n  2\nENTITIES\n"
        "  0\nHATCH\n  5\n50\n100\nAcDbEntity\n  8\n0\n100\nAcDbHatch\n 10\n0\n 20\n0\n 30\n0\n210\n0\n220\n0\n230\n1\n  2\nSOLID\n 70\n1\n 71\n0\n 91\n1\n 92\n2\n 72\n0\n 73\n1\n 93\n4\n"
        + pts + " 97\n0\n 75\n0\n 76\n1\n 98\n0\n450\n1\n451\n0\n460\n0.5\n461\n0\n452\n0\n462\n0\n453\n%d\n%s470\n%s\n  0\nENDSEC\n  0\nEOF\n" % (len(colors), g, name))
def one(label, src, text=None):
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t); (t / ".git").mkdir(); name = "in" + (src.suffix.lower() if src else ".dxf")
        if src: shutil.copy(src, t / name)
        else: (t / name).write_text(text, encoding="utf-8")
        v = script(t, 'const r = cad.open("%s").decompile(); return { code: r.code, loss: r.loss_report };' % name)
        r = v.get("result")
        if not r: print("===", label, "| decompile FAILED", str(v.get("message") or v)[:200]); return
        code = r["code"]; grads = [l[l.index('"gradient"'):][:260] for l in code.split("\n") if '"gradient"' in l]
        s = script(t, code + '\nreturn d.save("again.dxf").ok;')
        ok = s.get("result") is True
        print("===", label, "| hatches", code.count("d.hatch("), "gradients", len(grads), "| skipped", json.dumps(r["loss"].get("skipped_by_type")), "| run", "ok" if ok else "FAILED " + str(s.get("message") or s)[:260])
        for g in grads[:2]: print("     ", g)
        sys.stdout.flush()
rgb = lambda aci, v: " 63\n%d\n421\n%d\n" % (aci, v)
one("two RGB colors", None, dxf([rgb(5, 0x0C22C8), rgb(2, 0xFAF0BE)]))
one("two ACI colors", None, dxf([" 63\n5\n", " 63\n2\n"]))
one("RGB that equals an ACI", None, dxf([rgb(5, 0x0000FF), rgb(2, 0xFFFF00)]))
one("unknown name", None, dxf([rgb(5, 0x0C22C8), rgb(2, 0xFAF0BE)], "WAVES"))
for f in sorted((root / "public_dwgs").rglob("*.dwg")) + [root / "synthetic_parity_ac1032.dwg"] + sorted(root.rglob("*.dxf")): one(f.name, f)
