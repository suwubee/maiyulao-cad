import json, subprocess, sys, tempfile
binary = sys.argv[1]
ws = tempfile.mkdtemp()
def run(code):
    p = subprocess.run([binary, "eval", "--workspace", ws, "--code", code, "--json"], capture_output=True, text=True, cwd=ws)
    try:
        return json.loads(p.stdout)["result"]
    except Exception:
        return (p.stdout + p.stderr)[:500]
code = run('const d=new cad.Drawing({units:"mm"}); d.ellipse([0,0],20,10); d.save("orig.dwg"); return cad.open("orig.dwg").decompile({include_code:true}).code;')
print(code)
lines = [l for l in code.splitlines() if l.startswith("d.ellipse(")]
print(run('const d = new cad.Drawing({ units: "mm" });' + lines[0] + 'd.save("rebuilt.dwg"); return cad.open("rebuilt.dwg").entities({}).map(e=>[e.length,e.area,e.closed]);'))
print(run('const d=new cad.Drawing(); d.line(0,0,1000,0); d.save("solo.dxf"); const r = cad.open("solo.dxf").segmentRelations({max_cap_len:100,bbox:[0,-1,80,1]}); return [r.raw_len, r.short_cap_len, r.unique_len];'))
