"""Wall time of the reading commands with each published build."""
import glob, os, subprocess, time
exes = sorted((p for p in glob.glob("exe/*/**/maiyulao-cad", recursive=True) if os.path.isfile(p)))
runs = [("inspect",), ("measure",), ("measure", "--loops"), ("audit",), ("render", "-o", "out.jpg"), ("render", "-o", "out.pdf")]
print(exes)
for src in sorted(glob.glob("draw/*")):
    print("==", os.path.basename(src))
    for exe in exes:
        cells = []
        for cmd, *rest in runs:
            t = time.time()
            try:
                r = subprocess.run([exe, cmd, src, *rest, "--json"], capture_output=True, timeout=240)
                cells.append(f"{' '.join([cmd, *rest])} {time.time() - t:.1f}s rc{r.returncode} {len(r.stdout) // 1024}KB")
            except subprocess.TimeoutExpired:
                cells.append(f"{cmd} >240s")
        print("  ", exe.split("/")[1], " | ".join(cells), flush=True)
