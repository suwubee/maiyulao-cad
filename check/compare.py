"""The same drawings as PDF, written by main and by the change."""
import collections, glob, os, re, subprocess, sys, time
import numpy as np
import pikepdf

MAIN, CHANGE, OUT = sys.argv[1:4]
os.makedirs(OUT, exist_ok=True)


def export(exe, src, layout, dst):
    if os.path.exists(dst):
        os.remove(dst)
    t = time.time()
    r = subprocess.run([exe, "render", src, "-o", dst, "--layout", layout, "--json"], capture_output=True, text=True, timeout=900)
    return time.time() - t, os.path.exists(dst), (r.stderr or r.stdout)[-160:].replace("\n", " ")


def ops(path):
    """Every operator of every page with its numbers."""
    out = []
    with pikepdf.open(path) as pdf:
        for page in pdf.pages:
            for operands, op in pikepdf.parse_content_stream(page):
                nums = []
                for o in operands:
                    try:
                        nums.append(float(o))
                    except (TypeError, ValueError):
                        nums.append(None)
                out.append((str(op), nums, [str(o) for o in operands]))
    return out


def picture(pdf, dpi, box=None):
    cmd = ["pdftoppm", "-r", str(dpi), "-f", "1", "-l", "1", "-singlefile"]
    if box:
        cmd += ["-x", str(box[0]), "-y", str(box[1]), "-W", "1600", "-H", "1200"]
    subprocess.run([*cmd, pdf, pdf], check=True, capture_output=True, timeout=600)
    raw = open(pdf + ".ppm", "rb").read()
    m = re.match(rb"P6\s+(\d+)\s+(\d+)\s+255\s", raw)
    return np.frombuffer(raw[m.end():], np.uint8).astype(int).reshape(-1, 3)


def differ(a, b, dpi, box=None):
    x, y = picture(a, dpi, box), picture(b, dpi, box)
    return "size!" if x.shape != y.shape else f"{100 * (np.abs(x - y).max(1) > 48).mean():.3f}%"


total = [0, 0]
for src in sys.argv[4:]:
    for layout in ("Model", "all"):
        a, b = f"{OUT}/main.pdf", f"{OUT}/change.pdf"
        ta, oka, ia = export(MAIN, src, layout, a)
        tb, okb, ib = export(CHANGE, src, layout, b)
        name = f"{os.path.basename(src)} [{layout}]"
        if not (oka and okb):
            print(f"{name}: no PDF, main {oka}, change {okb}{'' if oka == okb else ' DIFFERENT ' + ia + ib}")
            continue
        sa, sb = os.path.getsize(a), os.path.getsize(b)
        total[0] += sa
        total[1] += sb
        x, y = ops(a), ops(b)
        same = [o[0] for o in x] == [o[0] for o in y]
        far, other = 0.0, 0
        longest = 0
        if same:
            for (op, p, s), (_, q, t) in zip(x, y):
                if op in "mlc":
                    far = max([far] + [abs(u - v) for u, v in zip(p, q)])
                    longest = max([longest] + [len(v.split(".")[1]) for v in t if "." in v])
                elif s != t:
                    other += 1
        pic = " ".join([differ(a, b, 110), differ(a, b, 1200, (9000, 6000)), differ(a, b, 1200, (4000, 9000))])
        counts = collections.Counter(o[0] for o in y)
        print(f"{name}: {sa/1024:.0f} -> {sb/1024:.0f} KB {100*sb/sa:.0f}%, {ta:.1f}/{tb:.1f} s, operators {'same' if same else 'DIFFERENT'} (S {counts['S']}, fill {counts['f'] + counts['f*']}), points move <= {far:.5f}, decimals <= {longest}, other operands changed {other}, pixels that differ at 110 / 1200 / 1200 dpi: {pic}")
        sys.stdout.flush()
print(f"all together: {total[0]/1024:.0f} -> {total[1]/1024:.0f} KB")
