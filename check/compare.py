"""The same drawings as PDF before and after: every line with its pen and layer, pictures, sizes, times."""
import json, os, re, subprocess, sys, time
import numpy as np
import pikepdf
import pymupdf

BEFORE, AFTER, OUT = sys.argv[1:4]
os.makedirs(OUT, exist_ok=True)
STATE = {"RG", "rg", "G", "g", "K", "k", "w", "J", "j", "M", "d", "gs", "cs", "CS", "sc", "SC", "scn", "SCN", "ri", "i"}
PAINT = {"S", "s", "f", "f*", "B", "B*", "n", "W", "W*"}


def export(exe, src, layout, dst, points=None):
    env = dict(os.environ, **({"CAD_MIN_POINTS": str(points)} if points else {}))
    if os.path.exists(dst):
        os.remove(dst)
    t = time.time()
    r = subprocess.run([exe, "render", src, "-o", dst, "--layout", layout, "--json"], capture_output=True, text=True, timeout=900, env=env)
    return time.time() - t, os.path.exists(dst), (r.stderr or r.stdout)[-160:].replace("\n", " ")


def times(m, at):
    a, b, c, d, e, f = m
    A, B, C, D, E, F = at
    return (a*A + b*C, a*B + b*D, c*A + d*C, c*B + d*D, e*A + f*C + E, e*B + f*D + F)


def steps(path):
    """[(paint, layer, state, points on the page)], number of forms used, number of forms in the file"""
    out, used, forms, cache = [], [0], set(), {}

    def body(obj):
        key = obj.objgen
        if key not in cache:
            cache[key] = list(pikepdf.parse_content_stream(obj))
        return cache[key]

    def walk(ops, res, at, state, layer):
        saved, pts, curves, clip, gs = [], [], 0, False, res.get("/ExtGState", {})
        for operands, op in ops:
            op = str(op)
            if op == "q":
                saved.append((at, dict(state)))
            elif op == "Q":
                at, state = saved.pop()
            elif op == "cm":
                at = times([float(v) for v in operands], at)
            elif op in ("m", "l", "c"):
                v = [float(x) for x in operands]
                curves += op == "c"
                for i in range(0, len(v), 2):
                    pts.append((at[0]*v[i] + at[2]*v[i+1] + at[4], at[1]*v[i] + at[3]*v[i+1] + at[5]))
            elif op == "re":
                x, y, w, h = (float(v) for v in operands)
                for p, q in ((x, y), (x + w, y + h)):
                    pts.append((at[0]*p + at[2]*q + at[4], at[1]*p + at[3]*q + at[5]))
            elif op in STATE:
                if op == "gs":
                    d = gs[str(operands[0])]
                    state = {**state, "gs": tuple(sorted((k, str(v)) for k, v in d.items()))}
                elif op in ("cs", "CS"):
                    name = str(operands[0])
                    space = res.get("/ColorSpace", {}).get(name)
                    state = {**state, op: str(space[0]) if space is not None else name}
                else:
                    state = {**state, op: tuple(str(o) for o in operands)}
            elif op in PAINT:
                if op in ("W", "W*"):
                    clip = True
                    continue
                if clip:
                    state = {**state, "clip": state.get("clip", ()) + (tuple((round(x, 1), round(y, 1)) for x, y in pts),)}
                    clip = False
                if op != "n":
                    if curves == 4 and len(pts) in (13, 14):
                        a = np.asarray(pts[:13:3])
                        mid = a[:4].mean(0)
                        pts = [tuple(mid), (float(np.hypot(*(a[0] - mid))), 0.0)]
                    out.append((op, layer, state, pts))
                pts, curves = [], 0
            elif op == "BDC":
                p = res.get("/Properties", {}).get(str(operands[1]))
                layer = str(p.Name) if p is not None and "/Name" in p else layer
            elif op == "EMC":
                layer = ""
            elif op == "Do":
                x = res.XObject[str(operands[0])]
                if x.get("/Subtype") == "/Form":
                    used[0] += 1
                    forms.add(x.objgen)
                    walk(body(x), x.get("/Resources", {}), at, dict(state), layer)
                else:
                    out.append(("image", layer, (), [(at[4], at[5])]))
            elif op in ("Tj", "TJ", "sh", "'", '"'):
                out.append((op, layer, tuple(str(o)[:40] for o in operands), [(at[4], at[5])]))
    with pikepdf.open(path) as pdf:
        for page in pdf.pages:
            walk(list(pikepdf.parse_content_stream(page)), page.obj.Resources, (1, 0, 0, 1, 0, 0), {}, "")
            out.append(("page", "", (), []))
    return out, used[0], len(forms)


def judge(x, y):
    if len(x) != len(y):
        return f"DIFFERENT number of steps {len(x)} {len(y)}"
    far, pens, layers, kinds, first = 0.0, 0, 0, 0, ""
    for (op, la, st, p), (oq, lb, su, q) in zip(x, y):
        kinds += op != oq or len(p) != len(q)
        layers += la != lb
        if st != su:
            pens += 1
            if not (isinstance(st, dict) and isinstance(su, dict)):
                continue
            first = first or "; first other pen " + op + " " + str([(k, dict(st).get(k), dict(su).get(k)) for k in sorted({*dict(st), *dict(su)}) if dict(st).get(k) != dict(su).get(k)])[:300]
        if p and len(p) == len(q):
            far = max(far, float(np.abs(np.asarray(p) - np.asarray(q)).max()))
    return f"{len(x)} steps, other kind {kinds}, other layer {layers}, other pen {pens}, points move <= {far:.4f} pt{first}"


def picture(pdf, dpi, box=None, page=1):
    cmd = ["pdftoppm", "-r", str(dpi), "-f", str(page), "-l", str(page), "-singlefile"]
    if box:
        cmd += ["-x", str(box[0]), "-y", str(box[1]), "-W", "1600", "-H", "1200"]
    t = time.time()
    subprocess.run([*cmd, pdf, pdf], check=True, capture_output=True, timeout=600)
    t = time.time() - t
    raw = open(pdf + ".ppm", "rb").read()
    m = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\s", raw)
    return np.frombuffer(raw[m.end():], np.uint8).reshape(-1, 3), t


def drawn(pdf, dpi, box=None, page=1):
    with pymupdf.open(pdf) as doc:
        clip = pymupdf.IRect(box[0], box[1], box[0] + 1600, box[1] + 1200) if box else None
        page = doc[page - 1]
        clip = clip and pymupdf.Rect(clip) * (72 / dpi)
        pix = page.get_pixmap(dpi=dpi, clip=clip, alpha=False)
    return np.frombuffer(pix.samples, np.uint8).reshape(-1, 3), 0


def widen(src, dst):
    """The same file with 3 pt more room around every form."""
    with pikepdf.open(src) as pdf:
        for obj in pdf.objects:
            if isinstance(obj, pikepdf.Stream) and obj.get("/Subtype") == "/Form":
                x0, y0, x1, y1 = (float(v) for v in obj.BBox)
                obj.BBox = pikepdf.Array([x0 - 3, y0 - 3, x1 + 3, y1 + 3])
        pdf.save(dst)


def doubles(steps):
    out = []
    for digits in (9, 2):
        seen, n = set(), 0
        for op, layer, state, pts in steps:
            if op == "S" and len(pts) == 2:
                key = (layer, state.get("RG"), state.get("w"), tuple(sorted((round(p[0], digits) + 0.0, round(p[1], digits) + 0.0) for p in pts)))
                n += key in seen
                seen.add(key)
        out.append(n)
    return out


def mupdf(pdf):
    code = "import pymupdf,sys,time\nd=pymupdf.open(sys.argv[1]);t=time.time();d[0].get_pixmap(dpi=110);print(time.time()-t)"
    return float(subprocess.run([sys.executable, "-c", code, pdf], capture_output=True, text=True, timeout=600).stdout or "nan")


def read_back(exe, pdf):
    r = subprocess.run([exe, "inspect", pdf, "--json"], capture_output=True, text=True, timeout=900)
    text = re.sub(r"[^\s\"]*(before|after)\.pdf", "X", r.stdout)
    flat = {}

    def go(at, v):
        if isinstance(v, dict):
            for k, w in v.items():
                go(f"{at}.{k}", w)
        elif isinstance(v, list):
            flat[at + "#"] = len(v)
            for k, w in enumerate(v[:20]):
                go(f"{at}[{k}]", w)
        else:
            flat[at] = v
    try:
        go("", json.loads(text))
    except ValueError:
        flat["no JSON"] = (r.stdout + r.stderr)[:120]
    return flat


def differences(a, b):
    other = [f"{k[1:]}: {str(a.get(k))[:40]} | {str(b.get(k))[:40]}" for k in a.keys() | b.keys() if a.get(k) != b.get(k) and not re.search("bytes|size|_ms|time|sha|hash", k)]
    return f"{len(a)} values, {len(other)} differ " + "; ".join(sorted(other, key=len)[:14])


total = [0, 0]
for src in sys.argv[4:]:
    for layout in ("Model",) if src.startswith("drawings/") else ("Model", "all"):
        a, b = f"{OUT}/before.pdf", f"{OUT}/after.pdf"
        ta, oka, ia = export(BEFORE, src, layout, a)
        tb, okb, ib = export(AFTER, src, layout, b)
        name = f"{os.path.basename(src)} [{layout}]"
        if not (oka and okb):
            print(f"{name}: no PDF, before {oka}, after {okb}{'' if oka == okb else ' DIFFERENT ' + ia + ib}")
            continue
        sa, sb = os.path.getsize(a), os.path.getsize(b)
        total[0] += sa
        total[1] += sb
        same_file = open(a, "rb").read() == open(b, "rb").read()
        if same_file:
            print(f"{name}: {sa/1024:.0f} KB, same file")
            continue
        try:
            (x, ua, fa), (y, ub, fb) = steps(a), steps(b)
            verdict = judge(x, y)
        except Exception as e:
            ua = ub = fa = fb = -1
            verdict = f"NOT READ {type(e).__name__} {e}"
        print(f"{name}: {sa/1024:.0f} -> {sb/1024:.0f} KB {100*sb/sa:.0f}%, export {ta:.1f} -> {tb:.1f} s, forms {ua} of {fa} -> {ub} of {fb}")
        print("    ", verdict)
        w = f"{OUT}/wide.pdf"
        widen(b, w)
        smaller = sb < 0.99 * sa and layout == "Model"
        if smaller:
            ta, tb = (min(picture(f, 110)[1] for _ in range(3)) for f in (a, b))
            print(f"     time to draw: poppler {ta:.2f} -> {tb:.2f} s, mupdf {min(mupdf(a) for _ in range(3)):.3f} -> {min(mupdf(b) for _ in range(3)):.3f} s")
        for dpi, box in ((110, None), (300, None), (1200, (9000, 6000)), (1200, (4000, 9000)))[: 4 if smaller else 1]:
            row = []
            for tool in (picture, drawn):
                p, q, r = (tool(f, dpi, box)[0].astype(np.int16) for f in (a, b, w))
                far, wide = q - p, r - p
                row.append(f"{tool.__name__}: lighter {(far.max(1) > 48).sum()} darker {(far.min(1) < -48).sum()}, with wide bounds {(wide.max(1) > 48).sum()} {(wide.min(1) < -48).sum()}, of {len(p)}, dark {(p.min(1) < 128).sum()}")
            print(f"     {dpi} dpi {box or 'page'}:", "; ".join(row))
        print("     lines over each other, exactly / within 0.01 pt:", doubles(x), "->", doubles(y))
        if not src.startswith("drawings/"):
            t = time.time()
            print("     read back:", differences(read_back(AFTER, a), read_back(AFTER, b)), f"({time.time() - t:.1f} s)")
        sys.stdout.flush()
print(f"all together: {total[0]/1024:.0f} -> {total[1]/1024:.0f} KB")
