"""Compare AutoCAD's DXF of sample_AC1027 with itself after its made records moved by one handle."""
import pathlib, subprocess, sys
sys.path.insert(0, "scripts/eval")
import four_dim_metrics as m
base = pathlib.Path(sys.argv[1]); lines = base.read_text("utf-8", "surrogateescape").splitlines()
for i in range(0, len(lines) - 1, 2):
    code, value = lines[i].strip(), lines[i + 1].strip()
    if code in {"5", "105", "320", "330", "340", "350", "360", "361", "342", "343", "1005"}:
        try: n = int(value, 16)
        except ValueError: continue
        if n > 0xE8E: lines[i + 1] = f"{n + 1:X}"
moved = base.with_name("moved.dxf"); moved.write_text("\n".join(lines) + "\n", "utf-8", "surrogateescape")
snap = m._snapshot_dxf_tags(base)["handles"]
print("records", len(snap), {h: snap[h]["dict_360"] for h in ("528", "A35")})
print("fix:", m.oda_strict_compare_pair(base, moved, set()))
source = subprocess.run(["git", "show", "HEAD~2:scripts/eval/four_dim_metrics.py"], capture_output=True, text=True).stdout
old = {"__name__": "old", "__file__": "scripts/eval/old.py"}
import types; mod = types.ModuleType("old"); mod.__file__ = "scripts/eval/old.py"; sys.modules["old"] = mod
exec(compile(source, "old.py", "exec"), mod.__dict__)
print("old:", mod.oda_strict_compare_pair(base, moved, set()))
