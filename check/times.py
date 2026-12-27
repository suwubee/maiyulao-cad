"""Wall time and picture of the JPG with each published build."""
import glob, os, statistics, subprocess, time
exes = {p.split("/")[1]: p for p in glob.glob("exe/*/**/maiyulao-cad", recursive=True) if os.path.isfile(p)}
runs = {"jpg": ["render", "-o", "o.jpg"], "png": ["render", "-o", "o.png"], "pdf": ["render", "-o", "o.pdf"], "measure": ["measure"]}
for src in sorted(glob.glob("draw/*")):
    print("==", os.path.basename(src))
    for v in sorted(exes, key=lambda s: [int(x) for x in s.split(".")]):
        cells = []
        for name, (cmd, *rest) in runs.items():
            times = []
            for _ in range(3):
                for f in glob.glob("o.*"): os.remove(f)
                t = time.time(); r = subprocess.run([exes[v], cmd, src, *rest, "--json"], capture_output=True, timeout=240); times.append(time.time() - t)
            size = sum(os.path.getsize(f) for f in glob.glob("o.*")) // 1024
            cells.append(f"{name} {statistics.median(times):.2f}s rc{r.returncode} {size}KB")
            if name == "jpg" and "canteen" in src and v in ("12.0.0", "13.1.0"): print("     ", r.stdout.decode(errors="replace")[:1500])
        print("  ", v, " | ".join(cells), flush=True)
