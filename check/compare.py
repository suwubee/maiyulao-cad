"""Texts of a PDF saved as DWG, before and after the change."""
import json, pathlib, subprocess, sys, tempfile
old, new, repo = sys.argv[1:4]
JS = """
cad.render("a.dwg", "a.pdf");
cad.importPdf("a.pdf", "visual.dwg");
cad.importPdf("a.pdf", "recover.dwg", { mode: "recover" });
cad.open("a.pdf").saveAs("saved.dwg");
const out = {};
for (const n of ["visual", "recover", "saved"]) {
  const q = cad.query(n + ".dwg", { limit: 0 });
  out[n] = q.entities.filter((e) => /TEXT|ATTRIB/.test(e.type || e.etype || "")).map((e) => [e.text, e.bbox]);
}
return out;
"""
def run(b, *a, cwd):
    p = subprocess.run([b, *a], cwd=cwd, capture_output=True, text=True)
    if p.returncode: print("FAILED", a[:2], p.stdout[-600:], p.stderr[-600:])
    return p.stdout
res = {}
for tag, b in (("old", old), ("new", new)):
    d = tempfile.mkdtemp()
    run(b, "annotate", "--create", repo + "/examples/apartment.json", "-o", "a.dwg", cwd=d)
    r = json.loads(run(b, "eval", "--workspace", d, "--code", JS, "--json", cwd=d) or "{}")
    res[tag] = r.get("result", r)
    for n in ("visual", "saved"):
        t = run(b, "inspect", n + ".dwg", "--json", cwd=d)
        i = t.find("missing_shx")
        print(tag, n, "missing fonts:", t[i:i + 160].replace("\n", " ") if i >= 0 else None)
for n in ("visual", "recover", "saved"):
    a, b = res["old"].get(n, []), res["new"].get(n, [])
    print(n, "texts", len(a), len(b), "same words", [x[0] for x in a] == [x[0] for x in b])
    diffs = [(x[0], x[1], y[1]) for x, y in zip(a, b) if x[1] != y[1]]
    print("   boxes changed:", len(diffs))
    for w, p, q in diffs[:6]:
        print("   ", repr(w), "width", round(p[2] - p[0], 2), "->", round(q[2] - q[0], 2), "left", round(p[0], 2), round(q[0], 2))
