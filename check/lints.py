"""Clippy warnings per file that the new commit has and the old one has not."""
import collections, json, subprocess, sys
def warnings():
    found, crates = collections.Counter(), set()
    for args in (["-p", "maiyulao-cad", "--no-default-features", "--features", "cli"], ["--workspace", "--exclude", "maiyulao-cad"]):
        p = subprocess.run(["cargo", "clippy", "-q", "--locked", *args, "--all-targets", "--message-format=json"], capture_output=True, text=True)
        if p.returncode: print("clippy exit", p.returncode, p.stderr[-600:])
        for line in p.stdout.splitlines():
            m = json.loads(line)
            if m.get("reason") == "compiler-artifact" and "/registry/" not in m["manifest_path"]: crates.add(m["target"]["name"])
            if m.get("reason") != "compiler-message" or not m["message"]["spans"]: continue
            code = (m["message"].get("code") or {}).get("code"); span = next((s for s in m["message"]["spans"] if s["is_primary"]), m["message"]["spans"][0])
            found[(span["file_name"], code, m["message"]["message"][:140], span["text"][0]["text"].strip()[:90] if span["text"] else "")] += 1
    return found, crates
new, crates = warnings(); subprocess.run(["git", "checkout", "-q", sys.argv[1]], check=True); old, _ = warnings()
print("crates checked", len(crates), sorted(crates)[:40]); print("warnings old", sum(old.values()), "new", sum(new.values()))
for k, n in sorted((new - old).items()): print("ADDED", n, *k, sep=" | ")
