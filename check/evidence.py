"""Every PDF/DWF/DGN underlay in public DXF files: scale, clip boundary, page. Small text files only, read as data."""
import pathlib, re, sys
def pairs(p):
    raw = p.read_bytes()
    if raw[:22].startswith(b"AutoCAD Binary DXF") or b"\0" in raw[:200]: return []
    lines = raw.decode("utf-8", "replace").replace("\r\n", "\n").split("\n")
    return [(lines[i].strip(), lines[i + 1].strip()) for i in range(0, len(lines) - 1, 2)]
for root in sys.argv[1:]:
    for f in sorted(pathlib.Path(root).rglob("*")):
        if f.suffix.lower() != ".dxf" or not f.is_file() or f.stat().st_size > 60_000_000: continue
        if b"UNDERLAY" not in f.read_bytes(): continue
        ps = pairs(f); recs, cur, units = [], None, None
        for i, (c, v) in enumerate(ps):
            if c == "9" and v == "$INSUNITS" and i + 1 < len(ps): units = ps[i + 1][1]
            if c == "0":
                if cur: recs.append(cur)
                cur = [v] if re.fullmatch(r"(PDF|DWF|DGN)(UNDERLAY|DEFINITION)", v) else None
            elif cur: cur.append((c, v))
        if cur: recs.append(cur)
        if recs: print("##", f.relative_to(root), "INSUNITS", units)
        for r in recs[:8]:
            print("  ", r[0], " ".join(f"{c}={v[:70]}" for c, v in r[1:] if c in ("5", "340", "1", "2", "10", "20", "41", "42", "50", "280", "281", "282", "11", "21"))[:900])
