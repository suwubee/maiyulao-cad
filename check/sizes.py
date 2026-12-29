"""Bounds that query and inspect give for attached PDF pages, by the old and the new build."""
import glob, json, math, os, subprocess, sys, tempfile, time
import ezdxf, pikepdf
OLD, NEW, FAST, REPO = sys.argv[1], sys.argv[2], sys.argv[3], os.getcwd()
def run(b, args, cwd, t=900):
    s = time.time(); p = subprocess.run([b] + args, capture_output=True, text=True, cwd=cwd, timeout=t); return p, time.time() - s
def ask(b, args, cwd):
    p, t = run(b, args, cwd)
    return (json.loads(p.stdout) if p.returncode == 0 else {"error": (p.stdout + p.stderr)[-300:]}), t
def made(path, sizes, junk=0):
    pdf = pikepdf.new()
    for w, h, turn, crop in sizes:
        page = pdf.add_blank_page(page_size=(w, h)); page.obj.Contents = pdf.make_stream(b"1 w 10 10 m 50 50 l S " + os.urandom(junk).hex().encode().join([b"% ", b"\n"]))
        if turn: page.obj.Rotate = turn
        if crop: page.obj.CropBox = pikepdf.Array(crop)
    pdf.save(path, compress_streams=False)
def query(b, ws, extra=()):
    r, t = ask(b, ["query", "in.dxf", "--type", "UNDERLAY", "--json", *extra], ws)
    return [[round(v, 3) for v in e["bbox"]] for e in r.get("entities", [])] or r.get("error", r), [x for x in r.get("degraded_reasons", []) if "underlay" in x]
def inspect(b, ws):
    r, t = ask(b, ["inspect", "in.dxf", "--json"], ws); i = r.get("inspect", r); x = i.get("bbox") or {}
    return [round(x.get(k, math.nan), 3) for k in ("xmin", "ymin", "xmax", "ymax")]
def close(a, b): return len(a) == len(b) and all(abs(x - y) <= 0.02 * max(1, abs(y)) * 0.05 + 0.006 for x, y in zip(a, b))
W, H = 11.0, 8.5
def turned(w, h, a, x=0, y=0, sx=1, sy=1):
    c, s = math.cos(math.radians(a)), math.sin(math.radians(a)); p = [(x + c * sx * u - s * sy * v, y + s * sx * u + c * sy * v) for u, v in ((0, 0), (w, 0), (w, h), (0, h))]
    return [min(q[0] for q in p), min(q[1] for q in p), max(q[0] for q in p), max(q[1] for q in p)]
bad = 0
def case(name, build, want, layout=None):
    global bad
    ws = tempfile.mkdtemp(); made(ws + "/site.pdf", [(792, 612, 0, None), (792, 612, 90, None), (792, 612, 0, (72, 72, 360, 216))])
    doc = ezdxf.new("R2018"); build(doc, ws); doc.saveas(ws + "/in.dxf")
    extra = ["--layout", layout] if layout else []
    old, new = query(OLD, ws, extra), query(NEW, ws, extra); io, i = inspect(OLD, ws), inspect(NEW, ws)
    good = isinstance(new[0], list) and len(new[0]) == 1 and close(new[0][0], want) and (layout or close(i, want)); bad += not good
    print(("ok  " if good else "BAD ") + name.ljust(28), "want", [round(v, 3) for v in want], "\n     query  ", old, "->", new, "\n     inspect", io, "->", i)
def one(page=1, edit=None, file="site.pdf", **kw):
    def f(doc, ws):
        d = doc.add_underlay_def(file, "pdf", str(page)); u = doc.modelspace().add_underlay(d, insert=kw.get("insert", (0, 0, 0)), scale=kw.get("scale", (1, 1, 1)), rotation=kw.get("rotation", 0))
        if edit: edit(u)
    return f
print("--- one page")
case("scale 1", one(), [0, 0, W, H])
case("scale 25.4, moved", one(insert=(100, 200, 0), scale=(25.4,) * 3), [100, 200, 100 + 25.4 * W, 200 + 25.4 * H])
case("turned 30", one(rotation=30, insert=(5, 5, 0)), turned(W, H, 30, 5, 5))
case("mirrored", one(scale=(-1, 1, 1)), [-W, 0, 0, H])
case("seen from below", one(edit=lambda u: u.dxf.set("extrusion", (0, 0, -1)), insert=(3, 0, 0)), [3 - W, 0, 3, H])
case("page with /Rotate 90", one(2), [0, 0, H, W])
case("page with a crop box", one(3), [0, 0, 4, 2])
def clip(flags, path): return lambda u: (u.set_boundary_path(path), u.dxf.set("flags", flags))
case("clipped", one(edit=clip(3, [(2, 1), (9, 1), (7, 7), (3, 6)])), [2, 1, 9, 7])
case("clip switched off", one(edit=clip(2, [(2, 1), (9, 1), (7, 7), (3, 6)])), [0, 0, W, H])
case("page switched off", one(edit=lambda u: u.dxf.set("flags", 0)), [0, 0, W, H])
print("--- held by a block, a block in a block, an external reference, a viewport")
def block(doc, ws, deep=False):
    b = doc.blocks.new("B"); b.add_underlay(doc.add_underlay_def("site.pdf", "pdf", "1"), insert=(1, 1, 0))
    if deep: doc.blocks.new("C").add_blockref("B", (10, 0), dxfattribs={"xscale": 2, "yscale": 2})
    doc.modelspace().add_blockref("C" if deep else "B", (100, 0), dxfattribs={"rotation": 90})
case("block, turned 90", block, turned(W, H, 90, 99, 1))
case("block in a block", lambda d, w: block(d, w, True), turned(2 * W, 2 * H, 90, 98, 12))
def xref(doc, ws):
    os.mkdir(ws + "/xref"); os.rename(ws + "/site.pdf", ws + "/xref/plan.pdf"); child = ezdxf.new("R2018"); one(file="plan.pdf", insert=(1, 1, 0))(child, ws); child.saveas(ws + "/xref/child.dxf")
    doc.add_xref_def("xref/child.dxf", "CHILD"); doc.modelspace().add_blockref("CHILD", (50, 0), dxfattribs={"xscale": 3, "yscale": 3})
case("external reference", xref, [53, 3, 53 + 3 * W, 3 + 3 * H])
def paper(doc, ws): one()(doc, ws); doc.layout("Layout1").add_viewport((100, 100), (80, 60), (W / 2, H / 2), 60, status=2)
case("viewport", paper, [100 - W / 2, 100 - H / 2, 100 + W / 2, 100 + H / 2], "Layout1")
print("--- no size to read:", end=" ")
for name, kw in (("missing", dict(file="gone.pdf")), ("page 9 of 3", dict(page=9))):
    ws = tempfile.mkdtemp(); made(ws + "/site.pdf", [(792, 612, 0, None)] * 3); doc = ezdxf.new("R2018"); one(insert=(7, 8, 0), **kw)(doc, ws); doc.saveas(ws + "/in.dxf"); print(name, query(NEW, ws), end="; ")
print("\nbad:", bad)
print("--- time of a query, release build: file there / file missing")
for name, pages, junk, count in (("300 underlays of 300 pages", 300, 2000, 300), ("1 underlay, file of 190 MB", 4, 24_000_000, 1), ("300 underlays of one page", 1, 100, 300)):
    ws = tempfile.mkdtemp(); made(ws + "/site.pdf", [(792, 612, 0, None)] * pages, junk); doc = ezdxf.new("R2018"); msp = doc.modelspace()
    defs = [doc.add_underlay_def("site.pdf", "pdf", str(k + 1)) for k in range(min(pages, count))]
    for k in range(count): msp.add_underlay(defs[k % len(defs)], insert=(20 * k, 0, 0))
    doc.saveas(ws + "/in.dxf"); size = os.path.getsize(ws + "/site.pdf") >> 20; t = []
    for there in (True, False):
        if not there: os.rename(ws + "/site.pdf", ws + "/gone.bin")
        t.append(min(ask(FAST, ["query", "in.dxf", "--count-only", "--json"], ws)[1] for _ in range(3)))
        if there: r = query(FAST, ws)[1]; ti = min(run(FAST, ["inspect", "in.dxf", "--json"], ws)[1] for _ in range(2))
    print(name.ljust(28), size, "MB", "%.3f s / %.3f s" % tuple(t), "inspect %.3f s" % ti, r)
print("--- public drawings: same answers as before?")
SKIP = {"elapsed_ms", "timing", "timings", "duration_ms", "elapsed"}
def clean(v):
    if isinstance(v, dict): return {k: clean(x) for k, x in v.items() if k not in SKIP}
    return [clean(x) for x in v] if isinstance(v, list) else v
def diff(a, b, at=""):
    if type(a) is type(b) is dict: return [d for k in sorted(set(a) | set(b)) for d in diff(a.get(k), b.get(k), at + "." + k)]
    if type(a) is type(b) is list and len(a) == len(b): return [d for k, (x, y) in enumerate(zip(a, b)) for d in diff(x, y, at + "[%d]" % k)]
    return [] if a == b else ["%s: %s -> %s" % (at, str(a)[:60], str(b)[:60])]
same = other = 0
for f in sorted(g for g in glob.glob(REPO + "/tests/fixtures/**/*", recursive=True) if g.lower().endswith((".dwg", ".dxf")) and os.path.getsize(g) < 6_000_000):
    d = []
    for args in (["inspect", f, "--json"], ["query", f, "--json"], ["audit", f, "--json"]):
        try: d += [args[0] + x for x in diff(*(clean(ask(b, args, REPO)[0]) for b in (OLD, NEW)))]
        except Exception as e: d.append(args[0] + " " + str(e)[:100])
    if d: other += 1; print(os.path.basename(f), d[:4], len(d))
    else: same += 1
print("same", same, "different", other)
