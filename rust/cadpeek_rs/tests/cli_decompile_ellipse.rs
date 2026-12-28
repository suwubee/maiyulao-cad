#![cfg(feature = "cli")]
//! The code of a decompiled ellipse draws the same curve: a whole one stays closed, an arc open.
use acadrust::entities::Ellipse;
use acadrust::{CadDocument, DwgWriter, DxfVersion, DxfWriter, EntityType, Vector3};
use serde_json::Value;
use std::f64::consts::TAU;

#[path = "support/bounded_cli.rs"]
mod bounded_cli;
use bounded_cli::{hermetic_tempdir, path_str, run_json};

/// Start and end parameter, whether the normal points down, and whether the curve is closed.
const CURVES: [(f64, f64, bool, bool); 8] = [
    (0.0, TAU, false, true),
    (1.2, 1.2 + TAU, false, true),
    (0.0, TAU, true, true),
    // Almost once around, but open.
    (0.0, TAU - 1e-5, false, false),
    (0.0, TAU - 1e-9, false, false),
    (1.0 / 3.0, 2.5, false, false),
    (1.0 / 3.0, 2.5, true, false),
    // The end is stored a turn back.
    (5.0, 1.0, false, false),
];

#[test]
fn decompiled_ellipses_stay_closed_or_open() {
    let dir = hermetic_tempdir();
    let mut doc = CadDocument::new();
    doc.version = DxfVersion::AC1027;
    for (i, (start, end, mirrored, _)) in CURVES.into_iter().enumerate() {
        let center = Vector3::new(100.0 * i as f64, 0.0, 0.0);
        let mut el = Ellipse::from_center_axes(center, Vector3::new(20.0, 0.0, 0.0), 0.5);
        (el.start_parameter, el.end_parameter) = (start, end);
        el.normal.z = if mirrored { -1.0 } else { 1.0 };
        doc.add_entity(EntityType::Ellipse(el)).expect("add ellipse");
    }
    DwgWriter::write_to_file(dir.path().join("source.dwg"), &doc).expect("write DWG");
    DxfWriter::new(&doc).write_to_file(dir.path().join("source.dxf")).expect("write DXF");

    let eval = |code: &str| {
        let args = ["eval", "--workspace", path_str(dir.path()), "--code", code, "--json"];
        let mut out = run_json(&args, dir.path(), "eval");
        assert_eq!(out["ok"], true, "{out}");
        out["result"].take()
    };
    let curves = |file: &str| -> Vec<Value> {
        let row = "(e) => [e.bbox[0], e.closed, e.length, e.area || 0]";
        let sorted = "sort((a, b) => a[0] - b[0])";
        let code = format!("return cad.open({file:?}).entities({{}}).map({row}).{sorted};");
        eval(&code).as_array().expect("rows").clone()
    };
    for ext in ["dwg", "dxf"] {
        let source = format!("source.{ext}");
        let code = eval(&format!("return cad.open({source:?}).decompile({{ include_code: true }}).code;"));
        let code = code.as_str().expect("code");
        let lines: Vec<&str> = code.lines().filter(|l| l.starts_with("d.ellipse(")).collect();
        assert_eq!(lines.len(), CURVES.len(), "{code}");
        for copy in ["dwg", "dxf"].map(|to| format!("{ext}_copy.{to}")) {
            let drawing = lines.join("\n");
            eval(&format!("const d = new cad.Drawing({{ units: \"mm\" }});\n{drawing}\nreturn d.save({copy:?});"));
            let (before, after) = (curves(&source), curves(&copy));
            assert_eq!(before.len(), after.len(), "{copy}");
            for (i, (a, b)) in before.iter().zip(&after).enumerate() {
                let case = format!("{copy}: {} gives {b}, not {a}", lines[i]);
                assert_eq!(b[1], CURVES[i].3, "{case}");
                for k in [0, 2, 3] {
                    let (x, y) = (a[k].as_f64().expect("number"), b[k].as_f64().expect("number"));
                    assert!((x - y).abs() < 1e-9 * x.abs().max(1.0), "{case}");
                }
            }
        }
    }
}
