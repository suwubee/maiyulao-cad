"""Time of reading a PDF back, and what the recovery finds, for the PDF of main and of the change."""
import json, os, subprocess, sys, time
BEFORE, AFTER = sys.argv[1:3]
os.makedirs("back", exist_ok=True)
CODE = """const r = cad.importPdf("%s", "%s", {mode: "recover"}); const q = cad.query("%s", {type: "INSERT"});
return {report: r.recover_report, scale: r.scale_source, inserts: q.total || (q.instances || []).length};"""
for src in sys.argv[3:]:
    name = os.path.basename(src)[:-4].replace("-", "_")
    for label, exe in (("before", BEFORE), ("after", AFTER)):
        pdf = f"back/{name}_{label}.pdf"
        subprocess.run([exe, "render", src, "-o", pdf, "--layout", "Model", "--json"], capture_output=True, timeout=900)
        spent = []
        for _ in range(3):
            t = time.time()
            r = subprocess.run([AFTER, "inspect", pdf, "--json"], capture_output=True, timeout=900)
            spent.append(time.time() - t)
        print(f"{name} {label}: {os.path.getsize(pdf) // 1024} KB, inspect {min(spent):.2f} s, exit {r.returncode}, {len(r.stdout)} bytes of JSON", flush=True)
        out = f"{name}_{label}.dwg"
        t = time.time()
        r = subprocess.run([AFTER, "eval", "--workspace", "back", "--code", CODE % (os.path.basename(pdf), out, out)], capture_output=True, text=True, timeout=1500)
        try:
            found = json.dumps(json.loads(r.stdout).get("result"), sort_keys=True)[:900]
        except ValueError:
            found = (r.stdout + r.stderr)[-500:]
        print(f"     recovery {time.time() - t:.1f} s: {found}", flush=True)
