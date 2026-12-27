"""Where the time of the picture goes."""
import re, subprocess, time
EXE = "./mc"
def sh(*a): return subprocess.run(a, capture_output=True, text=True, errors="replace")
for src, out in (("draw/canteen.dwg", "o.jpg"), ("draw/canteen.dwg", "o.pdf"), ("draw/Switches.dwg", "o.jpg")):
    cmd = [EXE, "render", src, "-o", out, "--json"]
    t = time.time(); r = sh(*cmd); print(f"== {src} {out}: {time.time() - t:.1f}s rc{r.returncode}", flush=True)
    sh("perf", "record", "-F", "499", "-g", "-o", "perf.data", "--", *cmd)
    for title, args in (("self", ["--no-children", "--percent-limit", "1"]), ("with callees", ["--children", "--percent-limit", "4"])):
        text = sh("perf", "report", "-i", "perf.data", *args, "-g", "none", "--sort", "symbol", "--stdio").stdout
        print("--", title); print("\n".join(l[:150] for l in text.splitlines() if re.match(r"\s+\d", l))[:5500], flush=True)
