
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
P("arrow_smaller", d => { d.block("W",b=>b.polyline([[0,0],[16000,0]],{widths:[[2000,0],[0,0]]})); d.insert("W",10,50,{scale_x:0.005,scale_y:0.005}); });
P("arrow_smallest", d => { d.block("W",b=>b.polyline([[0,0],[80000,0]],{widths:[[10000,0],[0,0]]})); d.insert("W",10,50,{scale_x:0.001,scale_y:0.001}); });
P("arc", d => d.polyline([[10,50],[90,50]],{width:10,bulges:[0.5,0]}));
P("arc_x", d => { d.block("W",b=>b.polyline([[0,0],[80,0]],{width:10,bulges:[0.5,0]})); d.insert("W",10,50,{scale_x:1,scale_y:1.5}); });
return true;
"""

def svg_height(path):
    """Heights of the filled paths, and the pen widths of the others."""
    out = []
    for tag in re.findall(r"<path[^>]*>", open(path, encoding="utf-8").read()):
        d = re.search(r' d="([^"]+)"', tag).group(1)
        x = y = 0.0
        ys = []
        for cmd, args in re.findall(r"([MLHVZmlhvz])([^MLHVZmlhvz]*)", d):
            n = [float(v) for v in re.findall(r"-?(?:\d+\.?\d*|\.\d+)", args)]
            rel = cmd.islower()
            if cmd in "Hh":
                pts = [(v, None) for v in n]
            elif cmd in "Vv":
                pts = [(None, v) for v in n]
            else:
                pts = list(zip(n[::2], n[1::2]))
            for px, py in pts:
                x = x if px is None else px + (x if rel else 0)
                y = y if py is None else py + (y if rel else 0)
                ys.append(y)
        pen = re.search(r'stroke-width="([^"]+)"', tag)
        filled = 'fill="none"' not in tag and "fill=" in tag
        if ys and max(ys) - min(ys) < 500:
            out.append(round(max(ys) - min(ys), 2) if filled else "pen %s" % (pen and pen.group(1)))
    return out[:4]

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

print("sample", [t[:200] for t in re.findall(r"<path[^>]*>", open(ws + "/xonly.svg", encoding="utf-8").read())][:4])
