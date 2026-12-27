"""Trim and extend on an existing file, and options that a drawing does not know."""
import json, os, subprocess, sys
EXE = os.path.abspath(sys.argv[1]); os.makedirs("ws", exist_ok=True)
def js(title, code):
    r = subprocess.run([EXE, "eval", "--workspace", "ws", "--code", code, "--json"], capture_output=True, text=True, errors="replace")
    out = r.stdout or r.stderr
    try:
        d = json.loads(out); d = d.get("error") or d.get("returned") or d.get("result") or d
    except ValueError: d = out
    print(f"{title}: rc{r.returncode}", (json.dumps(d, ensure_ascii=False) if not isinstance(d, str) else d)[:700], flush=True)
js("base", """const d = new cad.Drawing({units:"mm"}); d.layer("A",{color:1}); d.line(0,0,100,0,{layer:"A",id:"long"}); d.line(60,-50,60,50,{layer:"A",id:"cut"}); d.line(0,20,40,20,{layer:"A",id:"short"}); return d.save("base.dxf");""")
js("base dwg", """const d = new cad.Drawing({units:"mm"}); d.layer("A",{color:1}); d.line(0,0,100,0,{layer:"A",id:"long"}); d.line(60,-50,60,50,{layer:"A",id:"cut"}); d.line(0,20,40,20,{layer:"A",id:"short"}); return d.save("base.dwg");""")
PICK = """const doc = cad.open("base.%s"); const es = doc.rawEntities ? doc.rawEntities({type:"LINE", lineage:true}) : []; const all = Array.isArray(es) ? es : (es.entities || []);
const f = (x) => all.find(x); const len = e => JSON.stringify(e);
const q = cad.query("base.%s", {type:"LINE"}); const qs = q.entities || q.hits || q.instances || [];
const at = (e, x0, y0, x1, y1) => e.bbox && Math.abs(e.bbox[0]-x0)<1 && Math.abs(e.bbox[1]-y0)<1 && Math.abs(e.bbox[2]-x1)<1 && Math.abs(e.bbox[3]-y1)<1;
const Q = [qs.find(e => at(e,0,0,100,0)), qs.find(e => at(e,60,-50,60,50)), qs.find(e => at(e,0,20,40,20))];
const H = Q.map(e => e && (e.handle_hex || e.handle)); const R = H.map(h => all.find(e => (e.handle_hex || e.handle) === h)); const L = R.map(e => e && e.lineage && e.lineage.id);
"""
js("shapes", PICK % ("dxf", "dxf") + "return {q: Q[0], raw: R[0], H, L};")
for ext in ("dxf", "dwg"):
    for kind in ("H", "Q", "R", "L"):
        js(f"{ext} trim by {kind}", PICK % (ext, ext) + f"""return doc.beginEdit().trim({kind}[0], [{kind}[1]], [80,0]).commit("t.{ext}");""")
        js(f"{ext} extend by {kind}", PICK % (ext, ext) + f"""return doc.beginEdit().extend({kind}[2], {kind}[1], {{end:"end"}}).commit("e.{ext}");""")
    js(f"{ext} fillet by L", PICK % (ext, ext) + f"""return doc.beginEdit().fillet(L[0], L[1], 5, {{picks:[[10,0],[60,40]]}}).commit("f.{ext}");""")
    js(f"{ext} offset by L", PICK % (ext, ext) + f"""return doc.beginEdit().offset(L[0], 5, [50,5]).commit("o.{ext}");""")
print("## options that nothing reads")
for o in ('{transparency:50}', '{true_color:"#FF8800"}', '{rgb:[255,136,0]}', '{color:"#FF8800"}', '{color:"ByLayer"}', '{linetype_scale:3}', '{colour:3}', '{width:2}', '{linewieght:0.5}'):
    js("line " + o, f"""const d = new cad.Drawing({{units:"mm"}}); d.line(0,0,100,0,{o}); return d.save("u.dxf");""")
js("layer rgb", """const d = new cad.Drawing({units:"mm"}); d.layer("A",{rgb:[1,2,3], transparency:50}); d.line(0,0,100,0,{layer:"A"}); return d.save("u.dxf");""")
