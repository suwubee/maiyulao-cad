"""Everything that differs when an old drawing is saved in the other format."""
import collections, difflib, json, pathlib, shutil, subprocess, sys, tempfile
exe, root = sys.argv[1], pathlib.Path(sys.argv[2]).resolve()
for f in sorted((root / "public_dwgs").glob("*.dwg")):
    for out in ("dxf", "dwg"):
        with tempfile.TemporaryDirectory() as t:
            t = pathlib.Path(t); (t / ".git").mkdir(); shutil.copy(f, t / "in.dwg")
            r = subprocess.run([exe, "eval", "--code", 'return cad.open("in.dwg").saveAs("save.%s").ok;' % out, "--workspace", str(t), "--json"], cwd=t, capture_output=True, text=True)
            try: v = json.loads(r.stdout)
            except ValueError: v = {"message": r.stdout[-300:]}
            ok = v.get("result") is True
            print("===", f.name, "->", out, "ok" if ok else "FAILED " + str(v.get("message") or v)[:300], flush=True)
            kinds = collections.defaultdict(list)
            for part in r.stderr.split("@@BEGIN ")[1:]:
                head, rest = part.split("\n", 1); a, b = rest.split("@@END")[0].split("\n@@OTHER\n")
                d = [l.rstrip() for l in difflib.unified_diff(a.split("\n"), b.split("\n"), lineterm="", n=2) if not l.startswith(("---", "+++", "@@"))]
                changed = tuple(sorted({l[1:].split(":")[0].strip() for l in d if l[:1] in "+-"}))
                kinds[a.split("\n")[0], changed].append((head, d))
            for (kind, changed), items in kinds.items():
                print("  --", len(items), "x", kind, "fields", changed[:12]); print("    ", items[0][0])
                for l in items[0][1][:24]: print("       ", l[:150])
