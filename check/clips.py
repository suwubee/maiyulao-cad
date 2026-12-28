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
LINE, FILL = " 2 w 18 72 m 270 72 l S", " 0 0 360 288 re f"
WINDOWS, TRI = "36 36 72 108 re 180 36 72 108 re", "36 36 m 252 36 l 36 144 l h"
CLIPS = [("rectangle W", OUT + " W n"), ("nested W", OUT + " " + IN + " W n"), ("nested W*", OUT + " " + IN + " W* n"), ("turned W", OUT + " " + TURNED + " W n"), ("turned W*", OUT + " " + TURNED + " W* n"), ("windows W", WINDOWS + " W n"), ("triangle W", TRI + " W n"),
  ("frame, then rect", OUT + " " + IN + " W* n 90 36 108 108 re W n"), ("rect, then frame", "90 36 108 108 re W n " + OUT + " " + IN + " W* n"), ("frame, then triangle", OUT + " " + IN + " W* n " + TRI + " W n"), ("restored by Q", "q " + OUT + " " + IN + " W* n Q")]
CASES = [(n + tag, c + what) for n, c in CLIPS for tag, what in ((" / line", LINE), (" / fill", FILL))]
print("--- cases: hatch area, length, hatches; poppler: black area, black part of the line")
for name, stream in CASES:
    ws = tempfile.mkdtemp(); pdf = pikepdf.new(); page = pdf.add_blank_page(page_size=(360, 288))
    page.obj.Contents = pdf.make_stream(stream.encode()); pdf.save(ws + "/in.pdf")
    subprocess.run(["pdftoppm", "-r", "144", "-gray", "-aa", "no", "in.pdf", "p"], cwd=ws)
    raw = open(glob.glob(ws + "/p*.pgm")[0], "rb").read(); px = raw.split(b"255\n", 1)[1]; black = px.count(0); row = px[720 * (576 - 144):720 * (577 - 144)].count(0)
    print(name.ljust(20), "poppler", round(black * (25.4 / 144) ** 2, 1), round(row * 25.4 / 144, 2), "old", area(sys.argv[1], "in.pdf", ws)[0], "new", area(sys.argv[2], "in.pdf", ws)[0])
print("--- many edges: seconds and result")
import math
for n in (2000, 9000, 12000):
    ws = tempfile.mkdtemp(); pdf = pikepdf.new(); page = pdf.add_blank_page(page_size=(360, 288))
    ring = [(180 + (140 if i % 2 else 120) * math.cos(2 * math.pi * i / n), 144 + (140 if i % 2 else 120) * math.sin(2 * math.pi * i / n)) for i in range(n)]
    c = "%.4f %.4f m " % ring[0] + " ".join("%.4f %.4f l" % q for q in ring[1:]) + " h W n 0.2 w "
    c += " ".join("%d %.2f m %d %.2f l S" % (0, 4 + i * 0.09, 360, 10 + i * 0.09) for i in range(3000)) + " "
    c += " ".join("%.2f %.2f 30 30 re f" % (10 + (i * 7) % 300, 5 + (i * 0.13) % 240) for i in range(2000))
    page.obj.Contents = pdf.make_stream(c.encode()); pdf.save(ws + "/in.pdf")
    (o, t0), (r, t1) = area(sys.argv[1], "in.pdf", ws), area(sys.argv[2], "in.pdf", ws)
    p, _ = run(sys.argv[2], ["render", "in.pdf", "-o", "x.dwg", "--layout", "Page 1", "--json"], ws)
    print(n, "old %.1fs" % t0, o, "new %.1fs" % t1, r, "simplified", '"simplified_clips": 1' in p.stdout or '"simplified_clips":1' in p.stdout)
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
