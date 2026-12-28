
import glob, hashlib, io, json, os, re, subprocess, sys, tempfile, time
import numpy as np
from PIL import Image
OLD, NEW = sys.argv[1:3]
REPO = os.getcwd()

def run(binary, args, cwd):
    t = time.time()
    p = subprocess.run([binary] + args, capture_output=True, text=True, cwd=cwd, timeout=600)
    return p, time.time() - t

SCRIPT = r"""
const P = (k, f) => { const d = new cad.Drawing({units:"mm"}); d.line(0,0,100,100); f(d); d.save(k + ".dwg"); d.close(); };
P("base", d => d.polyline([[10,50],[90,50]],{width:10}));
for (const k of ["scale","xonly","yonly"]) P(k, d => {
  const sx=k==="yonly"?1:2, sy=k==="xonly"?1:2;
  d.block("W",b=>b.polyline([[0,0],[80/sx,0]],{width:10/sy}));
  d.insert("W",10,50,{scale_x:sx,scale_y:sy});
});
P("mirror", d => { d.block("W",b=>b.polyline([[0,0],[40,0]],{width:10})); d.insert("W",90,50,{scale_x:-2,scale_y:1}); });
P("turned", d => { d.block("W",b=>b.polyline([[0,0],[0,80]],{width:5})); d.insert("W",10,50,{scale_x:2,scale_y:1,rotation_deg:-90}); });
P("nested", d => { d.block("I",b=>b.polyline([[0,0],[0,80]],{width:10})); d.block("W",b=>b.insert("I",0,0,{rotation_deg:-90})); d.insert("W",10,50,{scale_x:1,scale_y:1}); });
P("nested_x", d => { d.block("I",b=>b.polyline([[0,0],[0,40]],{width:10})); d.block("W",b=>b.insert("I",0,0,{rotation_deg:-90})); d.insert("W",10,50,{scale_x:2,scale_y:1}); });
P("tiny_x", d => { d.block("W",b=>b.polyline([[0,0],[4000,0]],{width:1000})); d.insert("W",10,50,{scale_x:0.02,scale_y:0.01}); });
P("dashed", d => { d.linetype && 0; d.block("W",b=>b.polyline([[0,0],[40,0]],{width:10})); d.insert("W",10,50,{scale_x:2,scale_y:1}); });
P("arrow", d => d.polyline([[10,50],[90,50]],{widths:[[10,0],[0,0]]}));
P("arrow_small", d => { d.block("W",b=>b.polyline([[0,0],[8000,0]],{widths:[[1000,0],[0,0]]})); d.insert("W",10,50,{scale_x:0.01,scale_y:0.01}); });
P("arc", d => d.polyline([[10,50],[90,50]],{width:10,bulges:[0.5,0]}));
P("arc_x", d => { d.block("W",b=>b.polyline([[0,0],[80,0]],{width:10,bulges:[0.5,0]})); d.insert("W",10,50,{scale_x:1,scale_y:1.5}); });
return true;
"""

def svg_height(path):
    best = None
    for m in re.finditer(r'<path[^>]* d="([^"]+)"', open(path, encoding="utf-8").read()):
        n = [float(v) for v in re.findall(r"-?\d+\.?\d*(?:e-?\d+)?", m.group(1))]
        ys = n[1::2]
        if len(n) >= 6:
            h = max(ys) - min(ys)
            best = h if best is None else max(best, h)
    return None if best is None else round(best, 2)

def png_band(path, x):
    a = np.asarray(Image.open(path).convert("L")).astype(int)
    bg = a[2, 2]
    col = np.abs(a[:, x * a.shape[1] // 1200] - bg) > 60
    # the longest run in this column; the diagonal is thin
    best = cur = 0
    for v in col:
        cur = cur + 1 if v else 0
        best = max(best, cur)
    return best

def pdf_back(binary, ws, k):
    code = 'cad.importPdf("%s.pdf","%s_back.dwg"); return cad.open("%s_back.dwg").entities({}).filter(e=>e.type!=="LINE"||e.length<99).map(e=>[e.type,e.bbox&&e.bbox.map(v=>Math.round(v*10)/10),e.area&&Math.round(e.area)]).slice(0,4);' % (k, k, k)
    p, _ = run(binary, ["eval", "--workspace", ws, "--code", code, "--json"], ws)
    try:
        return json.dumps(json.loads(p.stdout)["result"])[:260]
    except Exception:
        return (p.stdout + p.stderr)[-200:]

for name, binary in (("old", OLD), ("new", NEW)):
    ws = tempfile.mkdtemp()
    p, _ = run(binary, ["eval", "--workspace", ws, "--code", SCRIPT, "--json"], ws)
    print("---", name)
    if p.returncode:
        sys.exit("cannot draw: " + (p.stdout + p.stderr)[-400:])
    for f in sorted(glob.glob(ws + "/*.dwg")):
        k = os.path.basename(f)[:-4]
        for ext in ("png", "svg", "pdf"):
            p, _ = run(binary, ["render", k + ".dwg", "-o", k + "." + ext, "--layout", "Model"], ws)
            if p.returncode:
                sys.exit("cannot render %s.%s: %s" % (k, ext, (p.stdout + p.stderr)[-300:]))
        try:
            print(k.ljust(12), "png", png_band(ws + "/" + k + ".png", 350), "svg", svg_height(ws + "/" + k + ".svg"), "pdf back", pdf_back(binary, ws, k))
        except Exception as e:
            print(k, "error", e)

print("--- public drawings, old and new")
files = sorted(f for f in glob.glob(REPO + "/tests/fixtures/**/*", recursive=True) if f.lower().endswith((".dwg", ".dxf")) and os.path.getsize(f) < 20_000_000)
print(len(files), "files")
diff = drawn = 0
for f in files:
    row = {}
    for name, binary in (("old", OLD), ("new", NEW)):
        ws = tempfile.mkdtemp()
        out = {}
        total = 0
        for ext in ("svg", "pdf", "png"):
            try:
                p, t = run(binary, ["render", f, "-o", ws + "/o." + ext, "--layout", "Model"], REPO)
            except subprocess.TimeoutExpired:
                out[ext] = "timeout"; continue
            total += t
            try:
                b = open(ws + "/o." + ext, "rb").read()
            except OSError:
                out[ext] = "none"; continue
            if ext == "pdf":
                b = re.sub(rb"/(CreationDate|ModDate|ID)[^\n]*", b"", b)
            out[ext] = hashlib.sha1(b).hexdigest()[:8] + " %d" % len(b)
            if ext == "png":
                row.setdefault("img", {})[name] = np.asarray(Image.open(ws + "/o.png").convert("L")).astype(int)
        row[name] = (out, total)
    same = [e for e in ("svg", "pdf", "png") if row["old"][0].get(e) == row["new"][0].get(e)]
    drawn += all(row[n][0].get(e) not in (None, "none", "timeout") for n in row if n != "img" for e in ("svg", "pdf", "png"))
    if len(same) < 3:
        diff += 1
        img = row.get("img", {})
        px = "?"
        if len(img) == 2 and img["old"].shape == img["new"].shape:
            d = np.abs(img["old"] - img["new"]); px = "%d pixels > 40, max %d" % ((d > 40).sum(), d.max())
        print(os.path.basename(f), row["old"][0], row["new"][0], px, "%.1fs %.1fs" % (row["old"][1], row["new"][1]))
print("changed", diff, "of", len(files), "drawn in all formats:", drawn)
