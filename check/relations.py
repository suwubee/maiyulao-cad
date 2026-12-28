import json, os, shutil, subprocess, sys, tempfile, time

binary = sys.argv[1]
ISSUES = '''
function run(path, lines) {
  const d = new cad.Drawing();
  for (const line of lines) d.line(...line);
  d.save(path); d.close();
  const r = cad.open(path).segmentRelations({});
  return [r.raw_len, r.unique_len, r.unique_count];
}
function probe(file, line) {
  const d = new cad.Drawing();
  d.line(0,0,1000,0,{layer:"MAIN"}); d.line(...line,{layer:"REF"});
  d.save(file); d.close();
  return cad.open(file).segmentRelations({layer:"MAIN",against_layer:"REF",against_max_gap:20}).against_matched_len;
}
const a = [0,0,1000,0], b = [0,0,10,0.0005];
return { i873: [run("ab.dxf", [a,b]), run("ba.dxf", [b,a]), run("gap.dxf", [[0,0,500,0],[500.0009,0,1000,0]]),
  run("chain.dxf", [0,0.0009,0.0018,0.0027,0.0036].map(y=>[0,y,1000,y]))],
  i875: [probe("a.dxf",[0,1,1000,11]),probe("b.dxf",[0,1,10000,101]),probe("c.dxf",[0,35,2000,5]),probe("d.dxf",[0,5,1000,5])] };
'''
REAL = '''
const doc = cad.open(FILE);
const pick = (r) => ["main_count","main_len","unique_count","unique_len","paired_face_len","against_matched_len"].map((k) => +r[k].toFixed(6));
const t = [];
t.push(pick(doc.segmentRelations({})));
t.push(pick(doc.segmentRelations({ parallel_gap: [40, 350], max_cap_len: 350 })));
return t;
'''
def run(code, files=()):
    with tempfile.TemporaryDirectory() as ws:
        for f in files:
            shutil.copy(f, ws)
        t = time.time()
        p = subprocess.run([binary, "eval", "--workspace", ws, "--code", code, "--json"], capture_output=True, text=True, cwd=ws)
        try:
            return json.loads(p.stdout)["result"], time.time() - t
        except Exception:
            return (p.stdout + p.stderr)[:400], time.time() - t

print(json.dumps(run(ISSUES)[0]))
for name in ["canteen", "blocks_and_tables_-_metric", "sample_AC1015", "map-of-uae", "architectural_example-imperial", "plot_screening_and_fill_patterns", "lineweights"]:
    f = "tests/fixtures/public_dwgs/%s.dwg" % name
    out, secs = run(REAL.replace("FILE", json.dumps(name + ".dwg")), [f])
    print(name, "%.1fs" % secs, json.dumps(out))
