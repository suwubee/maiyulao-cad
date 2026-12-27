"""What surrounds the texts whose stated area audit reports as wrong."""
import collections, json, subprocess, sys
EXE = sys.argv[1]; C = "corpus/corpus/permissive/cad-data/canteen.dwg"
def run(*a):
    r = subprocess.run([EXE, *a, "--json"], capture_output=True, text=True, errors="replace")
    try: return json.loads(r.stdout)
    except ValueError: print("FAILED", a, (r.stdout + r.stderr)[-400:]); return {}
q = run("query", C, "--text", "m²", "--limit", "60")
items = q.get("entities") or q.get("hits") or q.get("instances") or []
print({k: v for k, v in q.items() if not isinstance(v, (list, dict))}); print(len(items)); [print(json.dumps(i, ensure_ascii=False)[:600]) for i in items[:4]]
m = run("measure", C, "--loops", "--limit", "0"); rows = m.get("loops") or m.get("rows") or m.get("closed_loops") or []
print("loop keys", list(m)[:40], len(rows)); print(json.dumps(rows[:1], ensure_ascii=False)[:900])
kinds = collections.Counter()
for i in items:
    x0, y0, x1, y1 = i["bbox"]; cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    around = sorted((r for r in rows if r["bbox"][0] <= cx <= r["bbox"][2] and r["bbox"][1] <= cy <= r["bbox"][3]), key=lambda r: r["area"])
    kinds[len(around)] += 1
    print(i.get("text"), "h", i.get("height"), "layer", i.get("layer"), i.get("block_path"), i.get("insert_handle_path"), [round(v) for v in i["bbox"]])
    for r in around[:4]: print("     ", round(r["area"] / 1e6, 3), r["source"], r["layer"], r.get("source_layers"), [round(v) for v in r["bbox"]], [t[:14] for t in r.get("contained_texts", [])[:5]], {k: str(v)[:140] for k, v in r.items() if k in ("handle", "handles", "origins", "measurement", "block_path", "insert_handle_path")})
print(kinds)
near = items[0]["bbox"] if items else [0, 0, 0, 0]
box = ",".join(str(v) for v in (near[0] - 1500, near[1] - 1500, near[2] + 1500, near[3] + 1500))
b = run("query", C, "--bbox=" + box, "--limit", "40")
for e in (b.get("entities") or b.get("hits") or b.get("instances") or []): print("  near", e["etype"], e["layer"], e.get("block_path"), e.get("insert_handle_path"), [round(v) for v in e["bbox"]], e.get("text"), e.get("closed"), round((e.get("area") or 0) / 1e6, 3))
r = run("measure", C, "--rooms"); print("rooms", {k: (v if not isinstance(v, list) else f"{len(v)} items {json.dumps(v[:2], ensure_ascii=False)[:900]}") for k, v in r.items()})
