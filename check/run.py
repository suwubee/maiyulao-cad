"""Everything that differs when an R14 drawing is saved as DXF, and the same objects in newer drawings."""
import difflib, json, pathlib, re, shutil, subprocess, sys, tempfile
exe, root = sys.argv[1], pathlib.Path(sys.argv[2]).resolve()
def lines(text):  # without the raw bytes and the layer handles, which nobody compares
    text = re.sub(r"raw_dwg_eed: \[.*?\n( +)\],?(?=\n)", lambda m: m[0] if len(m[0]) < 20 else "raw_dwg_eed: ...", text, flags=re.S)
    return re.sub(r"layer_handle: Some\(\s*Handle\(\s*\d+,\s*\),\s*\)", "layer_handle: None", text).split("\n")
for name in ("sample_AC1014", "sample_AC1015", "sample_AC1018"):
    with tempfile.TemporaryDirectory() as t:
        t = pathlib.Path(t); (t / ".git").mkdir(); shutil.copy(root / "public_dwgs" / (name + ".dwg"), t / "in.dwg")
        r = subprocess.run([exe, "eval", "--code", 'return cad.open("in.dwg").saveAs("save.dxf").ok;', "--workspace", str(t), "--json"], cwd=t, capture_output=True, text=True)
        print("=====", name, r.stdout[-200:].strip() if r.returncode else "saved", flush=True)
        for part in r.stderr.split("@@BEGIN ")[1:]:
            head, rest = part.split("\n", 1); a, b = rest.split("@@END")[0].split("\n@@OTHER\n")
            print("--", head)
            if name.endswith("14"): print("\n".join(l[:140] for l in difflib.unified_diff(lines(a), lines(b), lineterm="", n=4)))
        if not (t / "save.dxf").exists(): continue
        pairs = (t / "save.dxf").read_text(errors="replace").split("\n")
        pairs = [(pairs[i].strip(), pairs[i + 1].strip()) for i in range(0, len(pairs) - 1, 2)]
        starts = [i for i, p in enumerate(pairs) if p[0] == "0"] + [len(pairs)]
        for i, j in zip(starts, starts[1:]):
            if pairs[i][1] in ("ATTDEF", "ATTRIB"): print(pairs[i][1], " | ".join("%s=%s" % p for p in pairs[i + 1:j])[:1500])
