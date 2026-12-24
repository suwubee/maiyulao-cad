// Draw every decompiled hatch again: each on its own, then all that worked in one drawing.
const doc = cad.open("in.dwg", { layout: "Model", auto_rotate: false });
const c = doc.decompile({ include_hidden: true });
const lines = c.code.split("\n").filter((l) => l.startsWith("d.hatch("));
const handles = c.entities.filter((e) => e.type === "hatch").map((e) => e.handle);
const errors = {}, good = [], index = [];
let as_edges = 0;
const all = new cad.Drawing({ units: "mm" });
lines.forEach((line, i) => {
  const [boundary, options] = JSON.parse("[" + line.slice(8, -2) + "]");
  delete options.layer;
  if (boundary.edges) as_edges += 1;
  const one = new cad.Drawing({ units: "mm" });
  try {
    one.hatch(boundary, options);
    one.save("one_" + i + ".dxf");
    all.hatch(boundary, options);
    good.push(handles[i]);
    index.push(i);
  } catch (e) {
    try { one.close(); } catch (_) {}
    const why = String(e.message || e).slice(0, 100);
    errors[why] = (errors[why] || 0) + 1;
  }
});
if (good.length) all.save("all.dxf");
return { hatches: lines.length, as_edges, good, index, errors, loss: c.loss_report };
