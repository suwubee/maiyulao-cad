import json, pathlib, subprocess, sys
b, repo = sys.argv[1:3]
def run(*a, cwd=None):
    p = subprocess.run([b, *a], cwd=cwd, capture_output=True, text=True)
    return p.stdout if p.returncode == 0 else "FAILED " + p.stdout[-400:] + p.stderr[-400:]
for n in ("sample_AC1014.dwg", "sample_AC1015.dwg", "sample_AC1018.dwg", "sample_AC1027.dwg", "sample_AC1032.dwg"):
    f = pathlib.Path(repo, "tests/fixtures/public_dwgs", n)
    if not f.exists(): print(n, "not in the repository"); continue
    js = 'const q = cad.query(%s, { limit: 0 }); return { r: q.degraded_reasons, d: q.degraded, e: q.entities.filter((e) => /UNDERLAY|IMAGE/.test(JSON.stringify(e.type || e.etype))) };' % json.dumps(n)
    print(n, run("eval", "--workspace", str(f.parent), "--code", js, "--json")[:1500])
