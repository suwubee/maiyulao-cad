"""The extents that CAD programs stored in drawings with a PDF underlay, next to the page in points and in inches."""
import pathlib, sys
src = pathlib.Path("/tmp/src")
for f, page in ((src/"libredwg/test/test-data/2004/Underlay.dxf", (504, 648)), (src/"ACadSharp/samples/sample_AC1018_ascii.dxf", (595, 842)),
                (src/"ACadSharp/samples/sample_AC1032_ascii.dxf", (595, 842)), (src/"netDxf/TestDxfDocument/sample.dxf", (595.2756, 841.8898))):
    lines = f.read_bytes().decode("utf-8", "replace").replace("\r\n", "\n").split("\n")
    ps = [(lines[i].strip(), lines[i + 1].strip()) for i in range(0, len(lines) - 1, 2)]
    print("##", f.name)
    for i, (c, v) in enumerate(ps):
        if c == "9" and v in ("$EXTMIN", "$EXTMAX", "$ACADVER", "$INSUNITS"): print("  ", v, [x[1] for x in ps[i + 1:i + 3]])
        if c == "0" and v == "PDFUNDERLAY":
            d = {}
            for cc, vv in ps[i + 1:i + 60]:
                if cc == "0": break
                d.setdefault(cc, vv)
            x, y, s = float(d["10"]), float(d["20"]), float(d.get("41", 1))
            print("   underlay", d["5"], "owner", d.get("330"), "at", x, y, "scale", s, "rot", d.get("50", 0),
                  "| page end in inches", [round(x + page[0] / 72 * s, 3), round(y + page[1] / 72 * s, 3)], "in points", [round(x + page[0] * s, 1), round(y + page[1] * s, 1)])
