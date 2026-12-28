"""Fit-point splines in public DXF files: the end tangents next to the control points AutoCAD computed."""
import math, pathlib, sys

def splines(path):
    data = path.read_bytes()
    if data[:18] == b"AutoCAD Binary DXF": return
    lines = data.decode("utf-8", "replace").splitlines()
    pairs = [(lines[i].strip(), lines[i + 1].strip()) for i in range(0, len(lines) - 1, 2)]
    prog, rec = "", None
    for k, (g, v) in enumerate(pairs + [("0", "END")]):
        if g == "0":
            if rec and rec[0][1] in ("SPLINE", "HELIX"): yield rec
            rec = []
        if rec is not None: rec.append((g, v))

def points(rec, x):
    out = []
    for g, v in rec:
        if g == str(x): out.append([float(v), 0.0, 0.0])
        elif g == str(x + 10) and out: out[-1][1] = float(v)
        elif g == str(x + 20) and out: out[-1][2] = float(v)
    return out
sub = lambda a, b: [x - y for x, y in zip(a, b)]
size = lambda a: math.sqrt(sum(x * x for x in a))
seen = set()
for path in sorted(p for root in sys.argv[1:] for p in pathlib.Path(root).rglob("*") if p.suffix.lower() == ".dxf"):
    try: found = list(splines(path))
    except (ValueError, OSError) as e: print("skip", path.name, e); continue
    maker = path.read_bytes()[:3000].decode("latin1").replace("\r", "").split("$LASTSAVEDBY")[0][-0:]
    for rec in found:
        try:
            get = lambda c, d="0": next((v for g, v in rec if g == c), d)
            fit, ctrl, t0, t1 = points(rec, 11), points(rec, 10), points(rec, 12), points(rec, 13)
            knots = [float(v) for g, v in rec if g == "40"]
            flags = int(get("70")); deg = int(get("71"))
            if deg != 3 or len(ctrl) < 4 or len(knots) != len(ctrl) + 4 or not (t0 or t1): continue
            key = (tuple(map(tuple, ctrl)), tuple(map(tuple, fit)))
            if key in seen: continue
            seen.add(key)
            d0 = [3 * x / (knots[4] - knots[3]) for x in sub(ctrl[1], ctrl[0])]
            d1 = [3 * x / (knots[-4] - knots[-5]) for x in sub(ctrl[-1], ctrl[-2])]
            chord = sum(size(sub(a, b)) for a, b in zip(fit, fit[1:])) or size(sub(ctrl[-1], ctrl[0]))
            span = knots[-1] - knots[0]
            cells = []
            for name, d, t in (("start", d0, t0), ("end", d1, t1)):
                if not t or size(t[0]) == 0: cells.append(name + " none"); continue
                cos = sum(x * y for x, y in zip(d, t[0])) / (size(d) * size(t[0]) or 1)
                cells.append(f"{name} |T|={size(t[0]):.6g} |D|={size(d):.6g} D/T={size(d)/size(t[0]):.6g} D/speed={size(d)*span/chord:.6g} cos={cos:.6f}")
            print(f"{path.name[:34]:34} 70={flags} fits={len(fit)} ctrl={len(ctrl)} chord={chord:.6g} span={span:.6g} | " + " | ".join(cells))
        except (ValueError, ZeroDivisionError, IndexError) as e: print("skip one in", path.name, e)
