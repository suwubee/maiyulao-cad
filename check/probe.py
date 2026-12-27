"""Colours that a gradient hatch keeps in PNG, SVG and PDF."""
import json, os, re, struct, subprocess, sys, zlib
EXE = os.path.abspath(sys.argv[1]); os.makedirs("ws", exist_ok=True)
def run(*a):
    r = subprocess.run([EXE, *a], capture_output=True, text=True, errors="replace")
    return r.returncode, (r.stdout or r.stderr)
def pixels(path):
    b = open(path, "rb").read(); i = 8; data = b""; pal = None
    while i < len(b):
        n, t = struct.unpack(">I4s", b[i:i+8]); d = b[i+8:i+8+n]; i += 12 + n
        if t == b"IHDR": w, h, depth, kind, _, _, lace = struct.unpack(">IIBBBBB", d)
        elif t == b"PLTE": pal = d
        elif t == b"IDAT": data += d
    ch = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[kind]; assert lace == 0, "interlaced"
    raw = zlib.decompress(data); line = (w * ch * depth + 7) // 8; bpp = max(1, ch * depth // 8); prev = bytearray(line); rows = []; p = 0
    for _ in range(h):
        f = raw[p]; cur = bytearray(raw[p+1:p+1+line]); p += 1 + line
        for x in range(line):
            a = cur[x-bpp] if x >= bpp else 0; u = prev[x]; c = prev[x-bpp] if x >= bpp else 0
            if f == 1: cur[x] = (cur[x] + a) & 255
            elif f == 2: cur[x] = (cur[x] + u) & 255
            elif f == 3: cur[x] = (cur[x] + (a + u) // 2) & 255
            elif f == 4:
                q = a + u - c; da, du, dc = abs(q-a), abs(q-u), abs(q-c)
                cur[x] = (cur[x] + (a if da <= du and da <= dc else u if du <= dc else c)) & 255
        rows.append(bytes(cur)); prev = cur
    def at(x, y):
        r = rows[y]
        if kind == 3:
            k = r[x] if depth == 8 else (r[x * depth // 8] >> (8 - depth - (x * depth) % 8)) & ((1 << depth) - 1)
            return tuple(pal[3*k:3*k+3])
        return tuple(r[x*ch:x*ch+min(ch, 3)]) if ch >= 3 else (r[x*ch],) * 3
    return w, h, at
print(run("--version")[1].strip())
RGB = '[{pos:0,rgb:[255,0,0]},{pos:0.5,rgb:[0,255,0]},{pos:1,rgb:[0,0,255]}]'
TWO = '[{pos:0,rgb:[255,0,0]},{pos:1,rgb:[0,0,255]}]'
for name, colors, tag in (("LINEAR", RGB, "lin3"), ("LINEAR", TWO, "lin2"), ("SPHERICAL", RGB, "sph3"), ("SPHERICAL", TWO, "sph2"), ("CYLINDER", TWO, "cyl2")):
    code = f"""const d = new cad.Drawing({{units:"mm"}}); d.hatch([[0,0],[100,0],[100,100],[0,100]], {{gradient:{{name:"{name}",angle_deg:0,colors:{colors}}}}}); return d.save("{tag}.dxf");"""
    rc, out = run("eval", "--workspace", "ws", "--code", code, "--json")
    print("==", tag, "create rc", rc, "" if rc == 0 else out[:400], flush=True)
    if rc: continue
    dxf = open(f"ws/{tag}.dxf", encoding="utf-8", errors="replace").read().split("\n")
    print("  dxf 421:", [int(dxf[i+1]) for i in range(0, len(dxf)-1, 2) if dxf[i].strip() == "421"], "name", [dxf[i+1].strip() for i in range(0, len(dxf)-1, 2) if dxf[i].strip() == "470"])
    for ext in ("png", "svg", "pdf"):
        rc, out = run("render", f"ws/{tag}.dxf", "-o", f"ws/{tag}.{ext}")
        if rc: print("  ", ext, "rc", rc, out[:300]); continue
        if ext == "png":
            w, h, at = pixels(f"ws/{tag}.png"); print("   png", w, h, "middle row", [at(int(w*f), h//2) for f in (.1, .2, .3, .4, .5, .6, .7, .8, .9)]); print("       middle column", [at(w//2, int(h*f)) for f in (.1, .3, .5, .7, .9)])
        elif ext == "svg":
            s = open(f"ws/{tag}.svg", encoding="utf-8").read(); print("   svg gradients", s.count("Gradient"), "fills", sorted(set(re.findall(r'fill="(#[0-9a-fA-F]+)"', s))))
        else:
            b = open(f"ws/{tag}.pdf", "rb").read(); body = b
            for m in re.finditer(rb"stream\r?\n(.*?)endstream", b, re.S):
                try: body += zlib.decompress(m.group(1))
                except zlib.error: pass
            print("   pdf shading types", re.findall(rb"/ShadingType (\d)", body), "colours", re.findall(rb"/C[01] ?\[([^\]]*)\]", body)[:8])
