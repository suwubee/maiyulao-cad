import json, os, shutil, subprocess, sys, tempfile
exe = os.path.abspath(sys.argv[1])
tmp = tempfile.mkdtemp()
src = os.path.join(tmp, "lineweights.dwg")
shutil.copy("tests/fixtures/public_dwgs/lineweights.dwg", src)

def run(*args):
    r = subprocess.run([exe, *args], capture_output=True, text=True)
    try:
        return json.loads(r.stdout)
    except ValueError:
        print("NO JSON", args, r.stdout[:500], r.stderr[:500])
        return {}

def rows(path, *extra):
    body = run("query", path, "--no-rotate", "--limit", "0", "--json", *extra)
    print("  meta", {k: v for k, v in body.items() if k != "entities" and len(json.dumps(v)) < 300})
    return body.get("entities", [])

def key(r):
    return (r.get("handle_hex"), json.dumps(r.get("handle_path", r.get("instance_path"))))

base = rows(src)
print("rows", len(base), "handles", len({r["handle_hex"] for r in base}))
text = min((r for r in base if r.get("etype", r.get("type")) == "TEXT"), key=lambda r: int(r["handle_hex"], 16))
print("text", json.dumps(text, ensure_ascii=False)[:600])
h = text["handle_hex"]
version = run("query", src, "--dependencies", h, "--json").get("snapshot_version")
ops = {
    "mirror over x=0": [{"op": "mirror", "handles": [h], "axis": [[0, 0], [0, 1]], "keep_source": False}],
    "mirror twice": [{"op": "mirror", "handles": [h], "axis": [[0, 0], [0, 1]], "keep_source": False}] * 2,
    "color of the text": [{"op": "set", "handle_hex": h, "color": 6}],
    "color of a line": [{"op": "set", "handle_hex": "C8", "color": 6}],
    "array": [{"op": "array", "handle_hex": h, "rows": 2, "cols": 2, "spacing": [50, -30]}],
}
for name, operations in ops.items():
    print("==", name)
    spec, out = os.path.join(tmp, "edit.json"), os.path.join(tmp, "out.dwg")
    if os.path.exists(out):
        os.remove(out)
    json.dump({"snapshot_version": version, "operations": operations}, open(spec, "w"))
    body = run("annotate", src, "--edit", spec, "-o", out, "--json")
    if not body.get("ok"):
        print("  refused", json.dumps(body)[:600])
        continue
    after = rows(out)
    old, new = {key(r): r for r in base}, {key(r): r for r in after}
    print("  rows", len(after), "handles", len({r["handle_hex"] for r in after}))
    for k in old.keys() - new.keys():
        print("  GONE", json.dumps(old[k], ensure_ascii=False)[:900])
    for k in new.keys() - old.keys():
        print("  NEW ", json.dumps(new[k], ensure_ascii=False)[:900])
    for k in old.keys() & new.keys():
        if old[k].get("bbox") != new[k].get("bbox"):
            print("  MOVED", k, old[k].get("bbox"), new[k].get("bbox"))
