"""Findings of the survey, each repeated on public drawings."""
import collections, concurrent.futures as cf, glob, json, os, subprocess, sys, time
EXE = sys.argv[1]
def run(*a, timeout=200):
    t = time.time()
    try: r = subprocess.run([EXE, *a, "--json"], capture_output=True, text=True, errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired: return None, "timeout", timeout
    try: return json.loads(r.stdout), r.stderr[-300:], time.time() - t
    except ValueError: return None, (r.stdout + r.stderr)[-300:], time.time() - t
files = sorted(f for f in glob.glob("corpus/corpus/**/*", recursive=True) if f.lower().endswith((".dwg", ".dxf")))
print(len(files), "files")
short = lambda f: f.replace("corpus/corpus/", "")
print("## A. hatches that count for no area")
def hatch(f):
    q, e, _ = run("query", f, "--type", "HATCH", "--limit", "2")
    if q is None: return f, "query failed " + e[:100], None, None
    n = next((q[k] for k in ("total_matches", "hit_count", "total") if isinstance(q.get(k), int)), None)
    if n == 0: return f, 0, None, None
    m, e, _ = run("measure", f)
    if m is None: return f, n, "measure failed " + e[:100], None
    first = (q.get("entities") or q.get("hits") or q.get("instances") or [None])[0]
    return f, n, {k: m.get(k) for k in ("hatch_area", "active_layout", "degraded", "degraded_reasons", "area_certainty", "excluded_nonplot_layers")}, first
with cf.ThreadPoolExecutor(4) as ex: rows = list(ex.map(hatch, files))
seen = collections.Counter()
for f, n, m, first in rows:
    kind = "no hatch" if n == 0 else "failed" if m is None or isinstance(m, str) else "zero" if not m["hatch_area"] else "ok"
    seen[kind] += 1
    if kind == "zero" or kind == "failed" and seen[kind] < 6: print(kind, short(f), n, json.dumps(m, ensure_ascii=False)[:420]); 
    if kind == "zero" and seen[kind] < 14: print("      ", json.dumps(first, ensure_ascii=False)[:700])
print(seen)
stem = collections.defaultdict(list)
for f, n, m, _ in rows:
    if isinstance(m, dict): stem[os.path.splitext(os.path.basename(f))[0].replace("_ascii", "").replace("_binary", "").replace("samples_", "")].append((f.rsplit(".", 1)[1], n, m["hatch_area"]))
print("pairs that differ:"); [print("  ", k, v) for k, v in stem.items() if len({(a, b) for _, a, b in v}) > 1]
print("## B. stated areas checked by audit")
tot = collections.Counter()
def audit(f): return f, run("audit", f)[0]
with cf.ThreadPoolExecutor(4) as ex:
    for f, a in ex.map(audit, files):
        c = (a or {}).get("area_checks") or []
        if not c: continue
        s = collections.Counter(x["status"] for x in c); tot.update(s)
        print(short(f), dict(s), "units", a.get("units_source"), a.get("inferred_scale")); [print("     ", json.dumps(x, ensure_ascii=False)[:200]) for x in c[:5]]
print(tot)
print("## C. fonts that inspect and render report")
C = next(f for f in files if f.endswith("cad-data/canteen.dwg"))
for args in (("inspect", C), ("render", C, "-o", "out/c.png"), ("doctor", C)):
    d, e, t = run(*args); print(args[0], f"{t:.1f}s", json.dumps({k: v for k, v in (d or {}).items() if "font" in k or "shx" in k}, ensure_ascii=False)[:900], e[:200] if d is None else "")
print("## D. comparing a drawing with a copy")
for args in (("diff", C, C), ("diff", C, C, "-o", "out/d.png")):
    d, e, t = run(*args); print(f"{t:.1f}s", json.dumps(d)[:300] if d else e)
print("## E. PDF to DWG in the help")
for args in (["render", "--help"], ["--help"]):
    h = subprocess.run([EXE, *args], capture_output=True, text=True).stdout; print(args, [l.strip()[:200] for l in h.splitlines() if "pdf" in l.lower()][:14])
