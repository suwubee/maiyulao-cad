import collections, json, pathlib, shutil, subprocess, sys, tempfile
exe, root = sys.argv[1], pathlib.Path(sys.argv[2]).resolve()
def cli(cwd, *args):
    r = subprocess.run([exe, *args], cwd=cwd, capture_output=True, text=True)
    try: return json.loads(r.stdout)
    except ValueError: return {"error": (r.stdout + r.stderr)[-500:]}
def save(t, a, b, lossy):
    (pathlib.Path(t) / "s.js").write_text('return cad.open("%s").saveAs("%s", {allow_lossy: %s});' % (a, b, lossy))
    v = cli(t, "eval", "--file", "s.js", "--workspace", t)
    r = v.get("result")
    if not isinstance(r, dict):
        print("  ", a, "->", b, lossy, "FAILED", str(v.get("message") or v)[:420], flush=True); return False
    print("  ", a, "->", b, lossy, r["version"], "| old check:", r["old_check"] or "passed", "| lossy", r["lossy"], "omitted", r["omitted"], "degraded", r["degraded"], flush=True)
    for w in r["warnings"][:4] + r["issues"]: print("        ", w[:420])
    return True
def diff(t, a, b):
    v = cli(t, "diff", a, b, "--layout", "Model", "--json")
    if "modified" not in v: print("   diff ERROR", str(v)[:200]); return
    why = collections.Counter((c["status"], c["entity_type"], c["detail"].split(":")[0]) for c in v["changes"])
    print("   diff", a, b, "of", v["total_b"], "changes", v["total_changes"], dict((" ".join(k), n) for k, n in why.most_common(5)), flush=True)
def one(f):
    with tempfile.TemporaryDirectory() as t:
        (pathlib.Path(t) / ".git").mkdir()
        src = "in" + f.suffix.lower(); shutil.copy(f, pathlib.Path(t) / src)
        print("===", f.name, flush=True)
        for out in ("dxf", "dwg"):
            name = "out." + out
            ok = save(t, src, name, "false") or save(t, src, name, "true")
            if ok: diff(t, src, name)
            v = cli(t, "annotate", src, "-o", "note." + out, "--note", "0,0,CHECK", "--json")
            print("   annotate ->", out, "ok" if v.get("ok") and "error_code" not in v else "REFUSED " + str(v.get("message"))[:300], v.get("degraded_reasons"), [w[:160] for w in (v.get("write_warnings") or [])[:8]], flush=True)
        if (pathlib.Path(t) / "out.dxf").exists() and src.endswith("dwg"):
            if save(t, "out.dxf", "back.dwg", "false") or save(t, "out.dxf", "back.dwg", "true"): diff(t, src, "back.dwg")
for f in [root / "public_dwgs" / "sample_AC1014.dwg"] + [f for f in sorted(root.rglob("*.dxf")) if f.name != "torture_master.dxf"] + [root / "torture_master.dxf"]: one(f)
