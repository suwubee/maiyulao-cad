"""PDF of every drawing with three builds: before v13, main and the change."""
import glob, json, os, re, subprocess, sys, time, zlib
import numpy as np, pikepdf, pymupdf
EXE = dict(zip(("old", "main", "fix"), sys.argv[1:4]))
os.makedirs("out", exist_ok=True)
MARK = re.compile(rb"/MaiyulaoOriginV1\s*<<\s*/K\s*/(\w+).*?BDC", re.S)
OPS = lambda b, op: len(re.findall(rb" " + op + rb"(?=\s)", b))
KIB = lambda n: f"{n / 1024:.0f}"
def render(label, src, extra=()):
    out = f"out/{label}.pdf"
    if os.path.exists(out): os.remove(out)
    t = time.time()
    subprocess.run([EXE[label], "render", src, "-o", out, "--layout", "Model", "--json", *extra], capture_output=True, timeout=900)
    return (os.path.getsize(out) if os.path.exists(out) else 0), time.time() - t
def kinds(label):
    with pikepdf.open(f"out/{label}.pdf") as pdf:
        c = pdf.pages[0].Contents
        data = c.read_bytes() if isinstance(c, pikepdf.Stream) else b"\n".join(s.read_bytes() for s in c)
    found = list(MARK.finditer(data)); sums = {}
    for m, nxt in zip(found, found[1:] + [None]):
        body = data[m.end(): nxt.start() if nxt else len(data)]
        s = sums.setdefault(m.group(1).decode(), [0, []]); s[0] += 1; s[1].append(body)
    rows = []
    for k, (n, bodies) in sums.items():
        b = b"".join(bodies)
        rows.append((len(zlib.compress(b, 6)), f"{k} {n}: {KIB(len(b))}/{KIB(len(zlib.compress(b, 6)))} KB, {OPS(b, b'c')} c {OPS(b, b'l')} l"))
    return "; ".join(r for _, r in sorted(rows, reverse=True)[:5])
def picture(label, dpi):
    with pymupdf.open(f"out/{label}.pdf") as d:
        p = d[0].get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY)
        return np.frombuffer(p.samples, np.uint8).reshape(p.height, p.stride)[:, :p.width].astype(np.int16)
def differ(a, b, dpi):
    x, y = picture(a, dpi), picture(b, dpi)
    return "other size" if x.shape != y.shape else f"{(abs(x - y) > 48).sum()} (max {abs(x - y).max()})"
CODE = """const r = cad.importPdf("%s.pdf", "%s.dwg", {mode: "%s"}); const n = {};
for (const t of ["INSERT","DIMENSION","SPLINE","ARC","CIRCLE","ELLIPSE","LWPOLYLINE","LINE","TEXT"]) { const q = cad.query("%s.dwg", {type: t}); n[t] = q.total_matches || q.hit_count || q.total || (q.instances || q.entities || q.hits || []).length; }
return n;"""
def back(label, mode):
    out = f"out/{label}.dwg"
    if os.path.exists(out): os.remove(out)
    t = time.time()
    r = subprocess.run([EXE["fix"], "eval", "--workspace", "out", "--code", CODE % (label, label, mode, label)], capture_output=True, text=True, timeout=900)
    try: found = json.dumps(json.loads(r.stdout).get("result"))
    except ValueError: found = (r.stdout + r.stderr)[-300:]
    return f"{mode} {time.time() - t:.1f} s {found}"
files = sorted(glob.glob("tests/fixtures/**/*.dwg", recursive=True) + glob.glob("tests/fixtures/**/*.dxf", recursive=True))
for src in files:
    size = {k: render(k, src) for k in EXE}
    if not all(s for s, _ in size.values()):
        print(os.path.basename(src), "no PDF", size); continue
    print(f"{os.path.basename(src)}: " + " -> ".join(f"{KIB(s)} KB {t:.1f} s" for s, t in size.values()), flush=True)
    if abs(size["fix"][0] - size["main"][0]) < 200: continue
    print("     main:", kinds("main")); print("     fix: ", kinds("fix"))
    for dpi in (110, 300):
        print(f"     {dpi} dpi pixels off: old-main", differ("old", "main", dpi), "| old-fix", differ("old", "fix", dpi), "| main-fix", differ("main", "fix", dpi), flush=True)
    for mode in ("visual", "recover"):
        for label in ("main", "fix"): print(f"     back {label}:", back(label, mode), flush=True)
    a = render("main", src, ("--plot",)); b = render("fix", src, ("--plot",))
    print("     --plot:", KIB(a[0]), "->", KIB(b[0]), "KB", flush=True)
