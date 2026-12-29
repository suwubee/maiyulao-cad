"""Draw drawings with attached PDF pages by the old and the new build and compare with poppler."""
import base64, glob, io, json, os, subprocess, sys, tempfile, time
import ezdxf, pikepdf
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
OLD, NEW, REPO = sys.argv[1], sys.argv[2], os.getcwd()
PX = 1000
def run(b, args, cwd, t=900):
    s = time.time(); p = subprocess.run([b] + args, capture_output=True, text=True, cwd=cwd, timeout=t); return p, time.time() - s
def made(path):
    pdf = pikepdf.new(); font = pdf.make_indirect(pikepdf.Dictionary(Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica))
    scan = Image.new("L", (300, 200), 255); d = ImageDraw.Draw(scan); d.ellipse((20, 20, 280, 180), outline=0, width=6); d.line((0, 0, 299, 199), fill=0, width=5)
    image = pdf.make_stream(scan.tobytes(), Type=pikepdf.Name.XObject, Subtype=pikepdf.Name.Image, Width=300, Height=200, ColorSpace=pikepdf.Name.DeviceGray, BitsPerComponent=8)
    vector = "2 w 36 36 720 540 re S 0 0 1 RG 100 100 m 400 500 l S 1 0 0 rg 500 100 150 80 re f 0 g BT /F1 40 Tf 420 450 Td (SITE PLAN) Tj ET 0 0.5 0 RG [18 9] 0 d 60 300 m 740 300 l S"
    for turn, content in ((0, vector), (90, vector), (0, "q 540 0 0 360 100 120 cm /Im0 Do Q")):
        page = pdf.add_blank_page(page_size=(792, 612)); page.obj.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=font), XObject=pikepdf.Dictionary(Im0=image))
        page.obj.Contents = pdf.make_stream(content.encode())
        if turn: page.obj.Rotate = turn
    pdf.save(path)
def poppler(pdf, page, ws):
    subprocess.run(["pdftoppm", "-r", "150", "-f", str(page), "-l", str(page), "-png", "-singlefile", pdf, "ref"], cwd=ws, check=True)
    return Image.open(ws + "/ref.png").convert("RGB")
def dark(im): return np.asarray(im.convert("L")) < 200
def grown(m): return np.asarray(Image.fromarray((m * 255).astype("uint8")).filter(ImageFilter.MaxFilter(9))) > 0
def inner(im):
    w, h = im.size; return im.crop((round(w * .025), round(h * .025), round(w * .975), round(h * .975)))
def match(a, b):
    b = b.resize(a.size); m = np.zeros((a.size[1], a.size[0]), bool); k = 14; m[k:-k, k:-k] = True
    x, y = dark(a) & m, dark(b) & m
    return "found %.3f extra %.3f" % ((y & grown(x)).sum() / max(1, y.sum()), (x & ~grown(y)).sum() / max(1, x.sum()))
def drawing(ws, pdf, page, box, edit=None, **kw):
    doc = ezdxf.new("R2018"); msp = doc.modelspace(); d = doc.add_underlay_def(pdf, "pdf", str(page))
    u = msp.add_underlay(d, insert=kw.pop("insert", (0, 0, 0)), scale=kw.pop("scale", (1, 1, 1)), rotation=kw.pop("rotation", 0))
    if edit: edit(u, msp)
    doc.saveas(ws + "/in.dxf")
def draw(b, ws, out, extra=()):
    p, t = run(b, ["render", "in.dxf", "-o", out, "--json", "--max-px", str(PX), "--max-kb", "9000", "--theme", "light", *extra], ws)
    if p.returncode: return None, (p.stdout + p.stderr)[-300:], t
    r = json.loads(p.stdout); return r, {k: r.get(k) for k in ("fallback_reason", "recommend_fallback", "width", "height", "world_bbox", "bbox") if k in r}, t
def shown(ws, out): return Image.open(ws + "/" + out).convert("RGB") if os.path.exists(ws + "/" + out) else Image.new("RGB", (40, 30), "red")
rows = []
def case(name, pdf, page, view, edit=None, ref=lambda im: im, **kw):
    ws = tempfile.mkdtemp(); os.link(pdf, ws + "/site.pdf") if os.stat(pdf).st_dev == os.stat(ws).st_dev else open(ws + "/site.pdf", "wb").write(open(pdf, "rb").read())
    drawing(ws, "site.pdf", page, view, edit, **kw); want = ref(poppler("site.pdf", page, ws)); pics = [want]
    box = ["--bbox=%s" % ",".join("%.6f" % v for v in view)] if view else []
    for tag, b in (("old", OLD), ("new", NEW)):
        r, info, t = draw(b, ws, tag + ".png", box); im = shown(ws, tag + ".png"); im = inner(im) if view else im; pics.append(im)
        print(name.ljust(22), tag, match(im, want), "%.1fs" % t, info, im.size)
    rows.append((name, pics))
    return ws
pdf = tempfile.mkdtemp() + "/made.pdf"; made(pdf)
W, H = 11.0, 8.5
print("--- the page alone, seen through its own box")
case("scale 1", pdf, 1, (0, 0, W, H))
case("scale 25.4, moved", pdf, 1, (100, 200, 100 + 25.4 * W, 200 + 25.4 * H), insert=(100, 200, 0), scale=(25.4, 25.4, 25.4))
case("turned 90", pdf, 1, (-H, 0, 0, W), rotation=90, ref=lambda im: im.rotate(90, expand=True))
case("mirrored x", pdf, 1, (-W, 0, 0, H), scale=(-1, 1, 1), ref=lambda im: im.transpose(Image.FLIP_LEFT_RIGHT))
case("page with /Rotate 90", pdf, 2, (0, 0, H, W))
case("scanned page", pdf, 3, (0, 0, W, H))
def cut(keep):
    def f(im):
        k = im.size[0] / W; out = Image.new("RGB", im.size, "white"); m = Image.new("L", im.size, 0 if keep else 255)
        ImageDraw.Draw(m).polygon([(x * k, im.size[1] - y * k) for x, y in ((2, 1), (9, 1), (7, 7), (3, 6))], fill=255 if keep else 0); out.paste(im, mask=m); ImageDraw.Draw(out).polygon([(x * k, im.size[1] - y * k) for x, y in ((2, 1), (9, 1), (7, 7), (3, 6))], outline="gray", width=2); return out
    return f
def clip(u, msp): u.set_boundary_path([(2, 1), (9, 1), (7, 7), (3, 6)]); u.dxf.flags = 3
case("clipped", pdf, 1, (0, 0, W, H), clip, ref=cut(True))
print("--- the whole drawing without a view box: a wall of 40 by 30 beside the page")
def wall(u, msp): msp.add_lwpolyline([(20, 0), (60, 0), (60, 30), (20, 30)], close=True)
case("beside a wall", pdf, 1, None, wall)
print("--- other states of the attachment, new build")
for name, page, file, edit in (("missing file", 1, "gone.pdf", wall), ("page 9 of 3", 9, "site.pdf", wall), ("off", 1, "site.pdf", lambda u, m: (wall(u, m), setattr(u.dxf, "flags", 0)))):
    ws = tempfile.mkdtemp(); open(ws + "/site.pdf", "wb").write(open(pdf, "rb").read()); drawing(ws, file, page, None, edit)
    for tag, b in (("old", OLD), ("new", NEW)): print(name.ljust(22), tag, draw(b, ws, tag + ".png")[1])
print("--- the same drawing as PDF and SVG")
ws = tempfile.mkdtemp(); open(ws + "/site.pdf", "wb").write(open(pdf, "rb").read())
for page in (1, 3):
    drawing(ws, "site.pdf", page, None); want = poppler("site.pdf", page, ws)
    for tag, b in (("old", OLD), ("new", NEW)):
        r, info, t = draw(b, ws, "o.pdf"); subprocess.run(["pdftoppm", "-r", "100", "-png", "-singlefile", "o.pdf", tag], cwd=ws)
        im = shown(ws, tag + ".png"); d = dark(im); ys, xs = np.where(d)
        im = im.crop((xs.min(), ys.min(), xs.max() + 1, ys.max() + 1)) if len(xs) else im
        r, i2, t = draw(b, ws, "o.svg"); svg = open(ws + "/o.svg").read() if os.path.exists(ws + "/o.svg") else ""
        print("page", page, tag, "pdf:", match(im, want), info, "| svg:", len(svg), "bytes,", svg.count("<image"), "images,", "SITE PLAN" in svg)
print("--- PDF files exported from public drawings, attached as underlays")
for f in sorted(g for g in glob.glob(REPO + "/tests/fixtures/**/*", recursive=True) if g.lower().endswith((".dwg", ".dxf")) and os.path.getsize(g) < 3_000_000)[:40]:
    ws = tempfile.mkdtemp(); pdf2 = ws + "/a.pdf"
    try:
        run(NEW, ["render", f, "-o", pdf2, "--json"], REPO, 300)
        if not os.path.exists(pdf2): continue
        with pikepdf.open(pdf2) as p: x0, y0, x1, y1 = [float(v) for v in p.pages[0].mediabox]
        if len(rows) < 13: case(os.path.basename(f)[:22], pdf2, 1, (0, 0, (x1 - x0) / 72, (y1 - y0) / 72))
        else: n = len(rows); case(os.path.basename(f)[:22], pdf2, 1, (0, 0, (x1 - x0) / 72, (y1 - y0) / 72)); del rows[n:]
    except Exception as e: print(os.path.basename(f), "not compared:", type(e).__name__, str(e)[:120])
print("--- public drawings without attached pages: same picture as before?")
same = other = 0
for f in sorted(g for g in glob.glob(REPO + "/tests/fixtures/**/*", recursive=True) if g.lower().endswith((".dwg", ".dxf")) and os.path.getsize(g) < 6_000_000):
    ws = tempfile.mkdtemp(); got = []
    for tag, b in (("old", OLD), ("new", NEW)):
        try: p, t = run(b, ["render", f, "-o", ws + "/" + tag + ".png", "--json"], REPO, 300)
        except subprocess.TimeoutExpired: got.append(("timeout", 0)); continue
        r = json.loads(p.stdout) if p.returncode == 0 else {}
        got.append((open(ws + "/" + tag + ".png", "rb").read() if os.path.exists(ws + "/" + tag + ".png") else p.returncode, r.get("fallback_reason")))
    if got[0] == got[1]: same += 1
    else: other += 1; print(os.path.basename(f), "differs, picture same:", got[0][0] == got[1][0], [g[1] for g in got])
print("same", same, "different", other)
cell = 300; sheet = Image.new("RGB", (3 * cell, len(rows) * 240), "gray"); d = ImageDraw.Draw(sheet)
for i, (name, pics) in enumerate(rows):
    for j, im in enumerate(pics):
        im = im.copy(); im.thumbnail((cell - 8, 222)); sheet.paste(im, (j * cell + 4, i * 240 + 14))
        d.text((j * cell + 4, i * 240 + 1), name + " / " + ("poppler", "old", "new")[j], fill="white")
out = io.BytesIO(); sheet.quantize(24).save(out, "PNG", optimize=True); text = base64.b64encode(out.getvalue()).decode()
print("--- sheet", sheet.size, len(text))
for i in range(0, len(text), 3000): print("@@" + text[i:i + 3000])
