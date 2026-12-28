const h = (label, total) => ({ label, total });
return cad.exportXlsx("totals.xlsx", { sheets: [{
  name: "Totals",
  headers: [h("Sum", "sum"), h("Zero", "sum"), h("Avg", "avg"), h("Min", "min"), h("Max", "max"), h("Count", "count"),
    h("Known", "sum"), h("Unknown", "sum"), h("No numbers", "avg"),
    { label: "Per row", row_formula: "{Sum} * 2", total: "sum" }, { label: "Filled", row_formula: "{Sum} * 2", total: "count" }],
  rows: [
    [1.5, 0, 2, -4, -4, "a", { f: "=A2*2", v: 3 }, "=A2", "n/a"],
    [2.25, 0, 5, { v: -7.5 }, { v: -7.5 }, "", 4, 1, true],
    [0.1, 0, null, null, null, { text: "b" }, true, 1, null],
  ],
}] }).sheets;
