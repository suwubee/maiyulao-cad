import collections, json, pathlib, shutil, subprocess, sys, tempfile, time
exe, folder = sys.argv[1], pathlib.Path(sys.argv[2]).resolve()
def cli(cwd, *args):
    r = subprocess.run([exe, *args], cwd=cwd, capture_output=True, text=True)
    try: return json.loads(r.stdout)
    except ValueError: return {"error": (r.stdout + r.stderr)[-300:]}
def diff(cwd, a, b, label):
    start = time.time()
    v = cli(cwd, "diff", str(a), str(b), "--layout", "Model", "--json")
    if "modified" not in v:
        print("  ", label, "ERROR", str(v)[:300], flush=True); return
    why = collections.Counter((c["entity_type"], c["detail"].split(":")[0]) for c in v["changes"] if c["status"] == "modified")
    print("  ", label, "of", v["total_b"], "added", v["added"], "removed", v["removed"], "modified", v["modified"], dict((" ".join(k), n) for k, n in why.most_common(9)), "%.1fs" % (time.time() - start), flush=True)
def edit(t, field, value):
    q = cli(t, "query", "out.dxf", "--layout", "Model", "--type", "LINE", "--limit", "50", "--json")
    rows = [r for r in q.get("entities", []) if not r.get("block_path")]
    if not rows: print("   edit", field, "no LINE"); return
    h = rows[0]["handle_hex"]
    spec = {"snapshot_version": q["snapshot_version"], "operations": [{"op": "set", "handle_hex": h, field: value}], "expected_changes": {"modified": [h]}, "dry_run": True}
    (pathlib.Path(t) / "edit.json").write_text(json.dumps(spec))
    v = cli(t, "annotate", "out.dxf", "--edit", "edit.json", "-o", "edited.dxf", "--json")
    print("   edit", field, h, v.get("closed_world") or str(v.get("error") or v)[:260], flush=True)
for f in sorted(folder.glob("*.dwg")):
    with tempfile.TemporaryDirectory() as t:
        (pathlib.Path(t) / ".git").mkdir()
        shutil.copy(f, pathlib.Path(t) / "in.dwg")
        print("===", f.name)
        diff(t, "in.dwg", "in.dwg", "itself")
        out = cli(t, "eval", "--file", str(pathlib.Path("check/save.js").resolve()), "--workspace", t)
        if not (pathlib.Path(t) / "out.dxf").exists(): print("   saveAs", str(out)[:300]); continue
        diff(t, "in.dwg", "out.dxf", "DWG and its DXF")
        edit(t, "linetype", "Continuous"); edit(t, "lineweight", 50)
print("=== one drawing in three versions")
for a, b in (("1014", "1015"), ("1015", "1018"), ("1018", "1015"), ("1014", "1018")):
    diff(".", folder / f"sample_AC{a}.dwg", folder / f"sample_AC{b}.dwg", f"AC{a} and AC{b}")
