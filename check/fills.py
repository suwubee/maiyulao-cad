import glob, json, os, subprocess, sys, tempfile, time
import pikepdf
REPO = os.getcwd()
def run(b, args, cwd, t=600):
    s = time.time(); p = subprocess.run([b] + args, capture_output=True, text=True, cwd=cwd, timeout=t); return p, time.time() - s
def area(b, pdf, ws, page="Page 1"):
    p, t = run(b, ["render", pdf, "-o", "o.dwg", "--layout", page, "--json"], ws)
    if p.returncode: return "import failed: " + (p.stdout + p.stderr)[-160:], t
    p, _ = run(b, ["measure", "o.dwg", "--json"], ws)
    if p.returncode: return "measure failed: " + (p.stdout + p.stderr)[-160:], t
    d = json.loads(p.stdout); q, _ = run(b, ["query", "o.dwg", "--type", "HATCH", "--limit", "1", "--json"], ws)
    return (round(d.get("hatch_area") or 0, 2), round(d["total_linear_length"], 2), json.loads(q.stdout).get("total")), t
OUT, IN, TURNED = "36 36 216 108 re", "108 54 72 72 re", "108 54 m 108 126 l 180 126 l 180 54 l h"
CASES = [(n + " " + op, c + " " + op) for n, c in (("same direction", OUT + " " + IN), ("turned back", OUT + " " + TURNED), ("one rectangle", OUT)) for op in ("f", "f*", "B", "B*")]
CASES.append(("star f", "144 160 m 186 32 l 77 111 l 211 111 l 102 32 l h f")); CASES.append(("star f*", "144 160 m 186 32 l 77 111 l 211 111 l 102 32 l h f*"))
print("--- cases: hatch area, length, hatches")
for name, stream in CASES:
    ws = tempfile.mkdtemp(); pdf = pikepdf.new(); page = pdf.add_blank_page(page_size=(360, 288))
    page.obj.Contents = pdf.make_stream(stream.encode()); pdf.save(ws + "/in.pdf")
    subprocess.run(["pdftoppm", "-r", "144", "-gray", "-aa", "no", "in.pdf", "p"], cwd=ws)
    raw = open(glob.glob(ws + "/p*.pgm")[0], "rb").read(); black = raw.split(b"255\n", 1)[1].count(0)
    print(name.ljust(20), "poppler", round(black * (25.4 / 144) ** 2, 1), "old", area(sys.argv[1], "in.pdf", ws)[0], "new", area(sys.argv[2], "in.pdf", ws)[0])
print("--- public drawings: exported to PDF, then read with both")
same = 0
files = sorted(f for f in glob.glob(REPO + "/tests/fixtures/**/*", recursive=True) if f.lower().endswith((".dwg", ".dxf", ".pdf")) and os.path.getsize(f) < 20_000_000)
for f in files:
    ws = tempfile.mkdtemp(); pdf = f
    if not f.lower().endswith(".pdf"):
        pdf = ws + "/in.pdf"; run(sys.argv[2], ["render", f, "-o", pdf], REPO)
        if not os.path.exists(pdf): print(os.path.basename(f), "no PDF"); continue
    try: (o, t0), (n, t1) = area(sys.argv[1], pdf, ws), area(sys.argv[2], pdf, ws)
    except subprocess.TimeoutExpired: print(os.path.basename(f), "timeout"); continue
    same += o == n
    if o != n or t1 > 1.3 * t0 + 0.5: print(os.path.basename(f), o, n, "%.1fs %.1fs" % (t0, t1))
print("same", same, "of", len(files))
