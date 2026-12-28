"""What AutoCAD's DXF of sample_AC1027 holds above the last handle of the DWG (E8E)."""
import collections, pathlib, sys
lines = pathlib.Path(sys.argv[1]).read_text("utf-8", "replace").splitlines()
pairs = [(lines[i].strip(), lines[i + 1].strip()) for i in range(0, len(lines) - 1, 2)]
recs, start = [], 0
for i, (g, v) in enumerate(pairs + [("0", "END")]):
    if g == "0":
        recs.append(pairs[start:i]); start = i
by = {}
for r in recs:
    h = next((v for g, v in r[:6] if g in ("5", "105")), None)
    if h: by[h] = r
def owner(r):
    depth = False
    for g, v in r:
        if g == "102": depth = v.startswith("{")
        elif g == "330" and not depth: return v
made = {h: r for h, r in by.items() if int(h, 16) > 0xE8E}
print("== records", len(by), "above E8E", len(made))
name = lambda h: by[h][0][1] if h in by else "missing"
print(collections.Counter((r[0][1], name(owner(r)), "made" if owner(r) in made else "kept") for r in made.values()).most_common(40))
print("== dictionaries made:", collections.Counter((name(owner(r)), tuple(v for g, v in r if g == "3")[:4]) for r in made.values() if r[0][1] == "DICTIONARY").most_common(20))
users = collections.Counter()
for h, r in by.items():
    if h in made: continue
    for g, v in r:
        if v in made and g in ("330", "340", "350", "360", "361", "342", "343"): users[(r[0][1], g, name(v))] += 1
print("== kept records that point at made ones:", users.most_common(30))
for h in ("747", "748", "12F2", "12F3"): print("==", h, by.get(h, [])[:8])
