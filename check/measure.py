"""Measure how much smaller the PDF gets if a repeated block is written once.

The marked PDF names the block instance of every run of the page content. Everything below works on
the real operators that the exporter wrote; nothing is estimated from the drawing."""
import collections, math, os, re, subprocess, sys, time, zlib
import numpy as np
import pikepdf

EXE, OUT = sys.argv[1], sys.argv[2]
NUM = rb"-?(?:\d+\.?\d*|\.\d+)"
PATH_OPS = (b"m", b"l", b"c", b"h")
PAINT = (b"S", b"f", b"f*", b"B", b"B*", b"s", b"n")


def export(src, dst, layout, mark):
    env = dict(os.environ)
    env.pop("CAD_PDF_MARK", None)
    if mark:
        env["CAD_PDF_MARK"] = "1"
    t = time.time()
    r = subprocess.run([EXE, "render", src, "-o", dst, "--layout", layout, "--json"], capture_output=True, text=True, env=env, timeout=900)
    if r.returncode or not os.path.exists(dst):
        return None, (r.stderr or r.stdout)[-300:]
    return time.time() - t, r.stdout


def content(page):
    c = page.obj.Contents
    parts = [c] if isinstance(c, pikepdf.Stream) else list(c)
    return b"\n".join(p.read_bytes() for p in parts)


def runs(page):
    """[(layer, instance, block, lines)] of the marked page, and the lines before the first run."""
    props = page.obj.Resources.get("/Properties", {})
    names = {k: str(v.Name) for k, v in props.items()}
    out, cur, head = [], None, []
    for line in content(page).split(b"\n"):
        m = re.fullmatch(rb"/OC (/\S+) BDC", line)
        if m:
            layer, inst, block = names[m[1].decode()].rsplit("|", 2)
            cur = (layer, int(inst), block, [])
            out.append(cur)
        elif line == b"EMC" and cur is not None:
            cur = None
        elif cur is None:
            head.append(line)
        else:
            cur[3].append(line)
    return out, head


def units(lines):
    """Split into balanced q ... Q pieces."""
    out, cur, depth = [], [], 0
    for line in lines:
        cur.append(line)
        if line == b"q":
            depth += 1
        elif line == b"Q":
            depth -= 1
            if depth == 0:
                out.append(cur)
                cur = []
    if cur:
        out.append(cur)
    return out


class Unit:
    """One drawing step. `sig` has no positions in it; `pts` are page points."""
    __slots__ = ("lines", "clip", "sig", "pts", "ok", "stroke", "state", "body")

    def __init__(self, lines, clip):
        self.lines, self.clip = lines, clip
        self.ok, self.stroke = False, False
        state, ops, pts = [], [], []
        flip = None
        self.sig = self.pts = self.state = self.body = None
        for line in lines[1:-1]:
            op = line.rsplit(b" ", 1)[-1]
            if op == b"cm":
                v = [float(x) for x in line.split()[:-1]]
                if flip is not None or v[:4] != [1, 0, 0, -1]:
                    return
                flip = v
            elif op in PATH_OPS:
                v = [float(x) for x in line.split()[:-1]]
                pts += [(v[i], v[i + 1]) for i in range(0, len(v), 2)]
                ops.append(op)
            elif op == b"Do":
                pts.append((0.0, 0.0))
                ops.append(line)
            elif op in PAINT:
                ops.append(op)
            elif op in (b"RG", b"rg", b"w", b"M", b"J", b"j", b"d", b"gs", b"G", b"g"):
                state.append(line)
            else:
                return
        if flip is None or not pts:
            return
        a = np.array(pts, dtype=np.float64)
        # page space, y up
        a = np.column_stack([a[:, 0] + flip[4], flip[5] - a[:, 1]])
        self.pts, self.state = a, tuple(state)
        self.sig = (tuple(state), tuple(ops))
        self.stroke = b"S" in ops
        self.body = [l for l in lines[1:-1] if l.rsplit(b" ", 1)[-1] in PATH_OPS]
        self.ok = True


def flatten(lines, clip=()):
    """Units of a run, each with the clip paths around it."""
    for u in units(lines):
        if u[0] != b"q":
            yield Unit([b"q", *u, b"Q"], clip)
            continue
        inner = next((i for i, l in enumerate(u[1:], 1) if l == b"q"), None)
        if inner is None:
            yield Unit(u, clip)
        else:
            yield from flatten(u[inner:-1], clip + (b"\n".join(u[1:inner]),))


def fit(p, q, tol):
    """Rotation, optional mirror and shift from p to q, or None. Also returns the kind."""
    d = q - p
    if np.abs(d - d[0]).max() <= tol:
        return "shift", (1.0, 0.0, 0.0, 1.0, d[:, 0].mean(), d[:, 1].mean())
    pc, qc = p - p.mean(0), q - q.mean(0)
    k = int(np.argmax((pc * pc).sum(1)))
    if (pc[k] ** 2).sum() < 1e-6:
        return None, None
    for mirror in (False, True):
        a = pc * (1, -1) if mirror else pc
        z = (a[:, 0] * qc[:, 0] + a[:, 1] * qc[:, 1]).sum() + 1j * (a[:, 0] * qc[:, 1] - a[:, 1] * qc[:, 0]).sum()
        s = abs(z) / (a * a).sum()
        if s < 1e-9:
            continue
        c, n = (z / abs(z)).real, (z / abs(z)).imag
        r = np.column_stack([a[:, 0] * c - a[:, 1] * n, a[:, 0] * n + a[:, 1] * c])
        e1, e2 = np.abs(r - qc).max(), np.abs(r * s - qc).max()
        if e1 <= tol:
            m = (c, n, n, -c) if mirror else (c, n, -n, c)
            t = q.mean(0) - np.array([m[0] * p.mean(0)[0] + m[2] * p.mean(0)[1], m[1] * p.mean(0)[0] + m[3] * p.mean(0)[1]])
            return ("mirror" if mirror else "turn"), (*m, *t)
        if e2 <= tol * 2:
            return "scale", None
    return None, None


def num(v):
    return (b"%.5f" % v).rstrip(b"0").rstrip(b".") if v % 1 else b"%d" % v


def rounded(line, digits):
    if line.rsplit(b" ", 1)[-1] not in PATH_OPS or line == b"h":
        return line
    v = line.split()
    out = []
    for x in v[:-1]:
        t = (b"%.*f" % (digits, float(x))).rstrip(b"0").rstrip(b".") if b"." in x else x
        out.append(b"0" if t in (b"-0", b"") else t)
    return b" ".join(out + [v[-1]])


def wrap_clips(items, coalesce):
    """items: (layer, clip, lines). Writes layer marks and clips; one clip per step, or one per change."""
    out, layer, clip = [], None, ()
    def close():
        nonlocal clip
        out.extend([b"Q"] * len(clip))
        clip = ()
    for lay, cl, lines in items:
        if lay != layer:
            if layer is not None:
                close()
                out.append(b"EMC")
            out.append(b"/OC /L%d BDC" % (zlib.crc32(lay.encode()) % 997))
            layer = lay
        if not coalesce or cl != clip:
            close()
            for c in cl:
                out.extend([b"q", c])
            clip = cl
        out.extend(lines)
        if not coalesce:
            close()
    close()
    out.append(b"EMC")
    return out


def merge_strokes(items):
    """Join neighbouring strokes with the same pen into one path, if nothing is transparent."""
    out, last = [], None
    for lay, cl, u in items:
        lines = u.lines
        key = None
        if u.ok and u.stroke and u.body and not any(s.endswith(b" gs") for s in u.state) and u.sig[1].count(b"S") == 1:
            key = (lay, cl, u.state, [l for l in lines if l.endswith(b" cm")][0])
        if key is not None and key == last:
            out[-1][2][-2:-2] = u.body
        else:
            out.append((lay, cl, list(lines)))
        last = key
    return out


def plan(rs, tol=0.01):
    """Pieces that repeat. Returns a list of (layer, clip, units, shared) with shared = (form, matrix)."""
    pieces = []
    for layer, inst, block, lines in rs:
        for u in flatten(lines):
            good = u.ok and inst != 0
            if good and pieces and pieces[-1][5] and pieces[-1][0] == layer and pieces[-1][1] == u.clip and pieces[-1][3] == inst:
                pieces[-1][2].append(u)
            else:
                pieces.append((layer, u.clip, [u], inst, block, good))
    seen, forms, kinds = collections.defaultdict(list), [], collections.Counter()
    placed = []
    for layer, clip, us, inst, block, good in pieces:
        size = sum(len(l) + 1 for u in us for l in u.lines)
        use = None
        if good:
            p = np.concatenate([u.pts for u in us])
            sig = hash(tuple(u.sig for u in us))
            kind = None
            for form in seen[sig][:200]:
                kind, m = fit(forms[form][0], p, tol)
                if m:
                    use = (form, m)
                    break
            if use:
                forms[use[0]][2] += 1
                kinds[kind] += size
            else:
                kinds["only by scale" if kind == "scale" else "first or single"] += size
                if len(seen[sig]) < 200:
                    seen[sig].append(len(forms))
                    forms.append([p, us, 1, size, block])
                    use = (len(forms) - 1, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0))
        else:
            kinds["not in a block" if inst == 0 else "text, pattern, image in a block"] += size
        placed.append((layer, clip, us, use))
    return placed, forms, kinds


def shared_items(placed, forms, only_shift):
    worth = lambda f: f[2] >= 3 and (f[2] - 1) * (f[3] - 45) > 1200
    out, used = [], {}
    for layer, clip, us, use in placed:
        if use and worth(forms[use[0]]) and not (only_shift and use[1][:4] != (1.0, 0.0, 0.0, 1.0)):
            i = used.setdefault(use[0], len(used))
            out.append((layer, clip, [b"q", b" ".join([num(v) for v in use[1]] + [b"cm"]), b"/Fb%d Do" % i, b"Q"]))
        else:
            out += [(layer, clip, u.lines) for u in us]
    return out, used


def write(pdf_path, pages, dst, digits=None):
    """Save a copy of the marked PDF with new page contents. pages: [(head, lines, forms, used)]"""
    pdf = pikepdf.open(pdf_path)
    if "/OCProperties" in pdf.Root:
        del pdf.Root.OCProperties
    fix = (lambda ls: [rounded(l, digits) for l in ls]) if digits is not None else (lambda ls: ls)
    for page, (head, lines, forms, used) in zip(pdf.pages, pages):
        res = page.obj.Resources
        if "/Properties" in res:
            del res.Properties
        dic = pikepdf.Dictionary({"/L%d" % i: pikepdf.Dictionary(Type=pikepdf.Name.OCG) for i in sorted({int(l[6:-4]) for l in lines if l.startswith(b"/OC /L")})})
        res.Properties = dic
        shared = pdf.make_indirect(pikepdf.Dictionary({k: v for k, v in res.items() if k != "/Properties"}))
        if used:
            xo = pikepdf.Dictionary(dict(res.get("/XObject", {}).items()))
            for f, i in used.items():
                p, us = forms[f][0], forms[f][1]
                body = b"\n".join(l for u in us for l in fix(u.lines))
                s = pdf.make_stream(zlib.compress(body, 6))
                s.Filter = pikepdf.Name.FlateDecode
                s.Type, s.Subtype = pikepdf.Name.XObject, pikepdf.Name.Form
                lo, hi = p.min(0) - 60, p.max(0) + 60
                s.BBox = pikepdf.Array([round(float(x), 2) for x in (*lo, *hi)])
                s.Resources = shared
                xo["/Fb%d" % i] = s
            res.XObject = xo
        c = pdf.make_stream(zlib.compress(b"\n".join(fix(head + lines)), 6))
        c.Filter = pikepdf.Name.FlateDecode
        page.obj.Contents = c
    pdf.save(dst, object_stream_mode=pikepdf.ObjectStreamMode.disable, compress_streams=True)
    return os.path.getsize(dst)


def picture(pdf, page=1):
    png = pdf + ".p"
    t = time.time()
    subprocess.run(["pdftoppm", "-r", "110", "-f", str(page), "-l", str(page), "-singlefile", pdf, png], check=True, capture_output=True, timeout=600)
    d = time.time() - t
    raw = open(png + ".ppm", "rb").read()
    m = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\s", raw)
    return np.frombuffer(raw[m.end():], np.uint8).astype(int), d


def what_is_in(path):
    pdf, sizes = pikepdf.open(path), collections.Counter()
    pages = set()
    for p in pdf.pages:
        c = p.obj.Contents
        for s in [c] if isinstance(c, pikepdf.Stream) else c:
            pages.add(s.objgen)
    for o in pdf.objects:
        if not isinstance(o, pikepdf.Stream):
            continue
        n = len(o.read_raw_bytes())
        kind = "page" if o.objgen in pages else str(o.get("/Subtype", "")) or ("pattern" if "/PatternType" in o else "other")
        sizes[kind] += n
        sizes[kind + " n"] += 1
    return dict(sizes)


def one(src, layout):
    name = re.sub(r"\W+", "_", os.path.basename(src)) + "_" + layout
    plain, marked = f"{OUT}/{name}.pdf", f"{OUT}/{name}.marked.pdf"
    t, info = export(src, plain, layout, False)
    if t is None:
        print(f"## {os.path.basename(src)} [{layout}]: no PDF: {info!r}")
        return
    size = os.path.getsize(plain)
    print(f"## {os.path.basename(src)} [{layout}] drawing {os.path.getsize(src)//1024} KB -> PDF {size//1024} KB in {t:.1f} s; layers lost: {'pdf_layers_unavailable' in info}")
    print("   parts:", what_is_in(plain))
    t, info = export(src, marked, layout, True)
    if t is None or "pdf_layers_unavailable" in info:
        print("   no marked PDF:", (info or "")[-200:])
        return
    pdf = pikepdf.open(marked)
    if os.environ.get("SAMPLE"):
        rs, head = runs(pdf.pages[0])
        print("   sample:", b" ~ ".join(head[:12])[:300], "|", b" ~ ".join(next((r[3] for r in rs if r[1]), rs[0][3])[:40])[:900])
    variants = collections.defaultdict(list)
    kinds, top, clipsteps, steps = collections.Counter(), collections.Counter(), 0, 0
    for page in pdf.pages:
        rs, head = runs(page)
        items = [(layer, u.clip, u) for layer, _, _, lines in rs for u in flatten(lines)]
        steps += len(items)
        clipsteps += sum(1 for i in items if i[1])
        raw = [(a, b, u.lines) for a, b, u in items]
        variants["today"].append((head, wrap_clips(raw, False), [], {}))
        variants["one clip per change"].append((head, wrap_clips(raw, True), [], {}))
        variants["joined strokes + clips"].append((head, wrap_clips(merge_strokes(items), True), [], {}))
        placed, forms, k = plan(rs)
        kinds.update(k)
        for f in forms:
            top[f[4]] += (f[2] - 1) * f[3]
        for label, only in (("blocks once, shift only", True), ("blocks once", False)):
            si, used = shared_items(placed, forms, only)
            variants[label].append((head, wrap_clips(si, False), forms, used))
        variants["blocks once + clips"].append((head, wrap_clips(si, True), forms, used))
    total = sum(kinds.values()) or 1
    print(f"   steps {steps}, with clip {clipsteps}; bytes by origin:", {k: f"{100*v/total:.1f}%" for k, v in kinds.most_common()})
    print("   repeated most:", [(b[-40:], v // 1024) for b, v in top.most_common(5)])
    base = None
    for label, digits in [("today", None), ("today", 3), ("today", 2), ("one clip per change", None), ("joined strokes + clips", None), ("blocks once, shift only", None), ("blocks once", None), ("blocks once + clips", None), ("blocks once + clips", 3)]:
        dst = f"{OUT}/{name}.v.pdf"
        try:
            n = write(marked, variants[label], dst, digits)
            pic, secs = picture(dst)
        except Exception as e:
            print(f"   {label} {digits}: FAILED {type(e).__name__} {str(e)[:200]}")
            continue
        if base is None:
            base, first = n, pic
        diff = np.abs(pic - first)
        forms = sum(len(v[3]) for v in variants[label])
        print(f"   {label + (f', {digits} decimals' if digits else ''):40s} {n//1024:7d} KB  {100*n/base:5.1f}%  forms {forms:4d}  picture: {100*(diff.reshape(-1,3).max(1) > 48).mean():.3f}% of pixels differ, drawn in {secs:.1f} s")


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    for spec in sys.argv[3:]:
        src, _, layout = spec.partition("@")
        try:
            one(src, layout or "Model")
        except Exception as e:
            import traceback
            print("   FAILED", src, traceback.format_exc()[-700:])
        sys.stdout.flush()
