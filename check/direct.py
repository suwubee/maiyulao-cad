"""Draw drawings with attached PDF pages by the old and the new build and compare with poppler."""
import base64, glob, io, json, os, subprocess, sys, tempfile, time
import ezdxf, pikepdf
import numpy as np
from PIL import Image, ImageDraw, ImageFilter
OLD = NEW = sys.argv[1]; REPO = os.getcwd()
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
print("--- underlay and the same PDF opened directly, both against poppler")
sheet = []
for f in sorted(g for g in glob.glob(REPO + "/tests/fixtures/**/*", recursive=True) if g.lower().endswith((".dwg", ".dxf")) and os.path.getsize(g) < 3_000_000)[:40]:
    ws = tempfile.mkdtemp(); run(NEW, ["render", f, "-o", ws + "/site.pdf", "--json"], REPO, 300)
    if not os.path.exists(ws + "/site.pdf"): continue
    with pikepdf.open(ws + "/site.pdf") as p: x0, y0, x1, y1 = [float(v) for v in p.pages[0].mediabox]
    w, h = (x1 - x0) / 72, (y1 - y0) / 72; want = poppler("site.pdf", 1, ws); drawing(ws, "site.pdf", 1, None)
    draw(NEW, ws, "u.png", ["--bbox=0,0,%.6f,%.6f" % (w, h)]); u = inner(shown(ws, "u.png"))
    p, _ = run(NEW, ["render", "site.pdf", "-o", "d.png", "--json", "--layout", "Page 1", "--max-px", str(PX), "--max-kb", "9000", "--theme", "light", "--bbox=0,0,%.6f,%.6f" % (w * 25.4, h * 25.4)], ws)
    d = inner(shown(ws, "d.png")); name = os.path.basename(f)[:22]
    print(name.ljust(22), "underlay/poppler", match(u, want), "| direct/poppler", match(d, want), "| underlay/direct", match(u, d), u.size, d.size)
    if name[:2] in ("02", "04", "06") or name.startswith(("Land", "synth", "tiny", "style")): sheet.append((name, [want, d, u]))
cell = 400; im = Image.new("RGB", (3 * cell, len(sheet) * 300), "gray"); dr = ImageDraw.Draw(im)
for i, (name, pics) in enumerate(sheet):
    for j, q in enumerate(pics):
        q = q.copy(); q.thumbnail((cell - 8, 282)); im.paste(q, (j * cell + 4, i * 300 + 14)); dr.text((j * cell + 4, i * 300 + 1), name + " / " + ("poppler", "direct", "underlay")[j], fill="white")
out = io.BytesIO(); im.quantize(24).save(out, "PNG", optimize=True); text = base64.b64encode(out.getvalue()).decode()
print("--- sheet", im.size, len(text))
for i in range(0, len(text), 3000): print("@@" + text[i:i + 3000])
