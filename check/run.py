"""Table cells whose text changes when a drawing is saved."""
import pathlib, shutil, subprocess, sys, tempfile
exe, root = sys.argv[1], pathlib.Path(sys.argv[2]).resolve()
for f in ("blocks_and_tables_-_metric.dwg", "sample_AC1018.dwg"):
    for out in ("save.dxf", "save.dwg"):
        with tempfile.TemporaryDirectory() as t:
            t = pathlib.Path(t); (t / ".git").mkdir(); shutil.copy(root / "public_dwgs" / f, t / "in.dwg")
            r = subprocess.run([exe, "eval", "--code", 'return cad.open("in.dwg").saveAs("%s").ok' % out, "--workspace", str(t), "--json"], cwd=t, capture_output=True, text=True)
            print("==", f, out, r.stdout[:60].replace("\n", " "))
            for l in r.stderr.splitlines():
                if l.startswith(("@@CELL", "@@BEFORE", "@@AFTER", "@@FIELD")): print(l[:3000])
