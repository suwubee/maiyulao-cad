"""The color of one place in a whole and in a cropped picture."""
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
code = """const d = new cad.Drawing({units:"mm"}); d.hatch([[0,0],[100,0],[100,100],[0,100]], {gradient:{name:"LINEAR",angle_deg:0,colors:[{pos:0,rgb:[255,0,0]},{pos:1,rgb:[0,0,255]}]}}); return d.save("g.dxf");"""
print(run("eval", "--workspace", "ws", "--code", code, "--json")[0])
def fill(path):
    w, h, at = pixels(path); y = h // 2
    xs = [x for x in range(w) if at(x, y) != (255, 255, 255)]
    return w, h, at, xs[0], xs[-1], y
for tag, extra in (("whole", []), ("left", ["--bbox=0,0,50,100"]), ("quarter", ["--bbox=0,0,25,25"]), ("middle", ["--bbox=40,40,60,60"])):
    rc, out = run("render", "ws/g.dxf", "-o", f"ws/{tag}.png", *extra)
    if rc: print(tag, rc, out[:300]); continue
    w, h, at, a, b, y = fill(f"ws/{tag}.png")
    print(tag, w, h, "filled", a, b, "colors", [at(a + (b - a) * k // 4, y) for k in range(5)], flush=True)
rc, out = run("render", "ws/g.dxf", "-o", "ws/tiles", "--tiles", "--min-zoom", "1", "--max-zoom", "1", "--json"); print("tiles", rc, out[:200] if rc else "")
for d, _, files in sorted(os.walk("ws/tiles")):
    for f in sorted(files):
        if f.endswith(".png"):
            path = os.path.join(d, f)
            try: w, h, at, a, b, y = fill(path)
            except IndexError: print(path, "empty"); continue
            print(path, w, h, "filled", a, b, "left", at(a, y), "right", at(b, y))
