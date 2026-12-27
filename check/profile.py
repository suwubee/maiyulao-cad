"""Where the time of the slow commands goes."""
import collections, json, os, re, subprocess, time
EXE = "./mc"
def sh(*a, **k): return subprocess.run(a, capture_output=True, text=True, errors="replace", **k)
for src, args in (("draw/canteen.dwg", ["measure"]), ("draw/Switches.dwg", ["inspect"]), ("draw/canteen.dwg", ["inspect"])):
    cmd = [EXE, args[0], src, *args[1:], "--json"]
    t = time.time(); r = sh(*cmd); print(f"== {' '.join(args)} {src}: {time.time() - t:.1f}s rc{r.returncode} {len(r.stdout)} bytes", flush=True)
    try:
        d = json.loads(r.stdout); print("keys", list(d)[:40]); print("timing", json.dumps({k: v for k, v in d.items() if "ms" in k or "tim" in k or "degraded" in k})[:1500])
    except ValueError: print(r.stdout[:300], r.stderr[:300])
    env = dict(os.environ, MAIYULAO_TRACE_JSONL="trace.jsonl")
    if os.path.exists("trace.jsonl"): os.remove("trace.jsonl")
    t = time.time(); sh(*cmd, env=env)
    if os.path.exists("trace.jsonl"):
        lines = open("trace.jsonl", errors="replace").read().splitlines()
        print(f"with trace {time.time() - t:.1f}s, {len(lines)} lines, {os.path.getsize('trace.jsonl')} bytes")
        n = collections.Counter()
        for l in lines:
            try: e = json.loads(l)
            except ValueError: continue
            n[str(e.get("node") or e.get("event") or e.get("name") or list(e)[:4])] += 1
        print(n.most_common(30))
        for l in lines:
            if "elapsed" in l or "_ms" in l or "duration" in l: print("  ", l[:260])
            if "partition_refused" in l and n["shown"] < 6: n["shown"] += 1; print("  R", l[:500])
    sh("perf", "record", "-F", "499", "-g", "-o", "perf.data", "--", *cmd)
    flat = sh("perf", "report", "-i", "perf.data", "--no-children", "-g", "none", "--percent-limit", "0.7", "--stdio").stdout
    print("-- self"); print("\n".join(l[:170] for l in flat.splitlines() if re.match(r"\s+\d", l))[:6000])
    incl = sh("perf", "report", "-i", "perf.data", "--children", "-g", "none", "--percent-limit", "4", "--stdio").stdout
    print("-- with callees"); print("\n".join(l[:190] for l in incl.splitlines() if re.match(r"\s+\d", l))[:9000], flush=True)
