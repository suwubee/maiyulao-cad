import json, pathlib, re, shutil, subprocess, sys, tempfile
b, repo = sys.argv[1:3]
pdf = "/tmp/src/ACadSharp/samples/pdf-definition.pdf"
def run(*a, cwd=None):
    p = subprocess.run([b, *a], cwd=cwd, capture_output=True, text=True)
    return p.stdout if p.returncode == 0 else "FAILED " + p.stdout[-400:] + p.stderr[-400:]
for name in (None, "pdf-definition.pdf", "..\\pdf-definition.pdf"):
    d = pathlib.Path(tempfile.mkdtemp()); shutil.copy(repo + "/tests/fixtures/public_dwgs/sample_AC1018.dwg", d / "a.dwg")
    if name: shutil.copy(pdf, d / name)
    print("## PDF beside the drawing:", name)
    r = run("render", "a.dwg", "-o", "a.svg", "--json", cwd=d)
    svg = (d / "a.svg").read_text() if (d / "a.svg").exists() else ""
    print("  svg", len(svg), re.findall(r"<svg[^>]*>", svg)[:1], "paths", svg.count("<path"), "| reply", r[:500].replace("\n", " "))
    print("  bbox", " ".join(run("bbox", "a.dwg", "--json", cwd=d).split())[:500])
    print("  scene", " ".join(run("eval", "--workspace", str(d), "--code", 'const o = cad.open("a.dwg"); return o.summary().bbox;', "--json", cwd=d).split())[:300])
