#![cfg(feature = "cli")]
//! A PDF saved as DWG or DXF names fonts in its `Standard` style, so CAD programs can show CJK notes.
use acadrust::{DwgReader, DxfReader};
use std::path::Path;

#[path = "support/bounded_cli.rs"]
mod bounded_cli;
use bounded_cli::{hermetic_tempdir, path_str, run_json};

fn standard_fonts(path: &Path) -> (String, String) {
    let doc = if path.extension().is_some_and(|e| e == "dwg") {
        DwgReader::from_file(path).expect("open DWG").read().expect("read DWG")
    } else {
        DxfReader::from_file(path).expect("open DXF").read().expect("read DXF")
    };
    let style = doc.text_styles.get("Standard").expect("Standard style");
    (style.font_file.clone(), style.big_font_file.clone())
}

#[test]
fn a_pdf_saved_as_dwg_or_dxf_names_the_default_fonts_850() {
    let dir = hermetic_tempdir();
    let code = r#"
        const d = new cad.Drawing({ units: "mm" });
        d.rect(0, 0, 200, 100);
        d.text(20, 60, "ROOM 101", { height: 8 });
        d.text(20, 30, "会议室", { height: 8 });
        d.save("page.dwg");
        cad.render("page.dwg", "page.pdf");
        for (const ext of ["dwg", "dxf"]) {
            cad.importPdf("page.pdf", "visual." + ext);
            cad.importPdf("page.pdf", "recover." + ext, { mode: "recover" });
            cad.open("page.pdf").saveAs("saved." + ext);
        }
        return cad.inspect("page.pdf");"#;
    let args = ["eval", "--workspace", path_str(dir.path()), "--code", code, "--json"];
    let result = run_json(&args, dir.path(), "save");
    // An opened PDF has no CAD fonts, so none of them is reported as missing.
    assert!(!result["result"].to_string().contains(".shx"), "{result}");

    let (pdf, drawn) = (dir.path().join("page.pdf"), dir.path().join("render.dwg"));
    run_json(&["render", path_str(&pdf), "-o", path_str(&drawn), "--json"], dir.path(), "render");
    let expected = ("simplex.shx".to_owned(), "gbcbig.shx".to_owned());
    for name in ["visual.dwg", "visual.dxf", "recover.dwg", "recover.dxf", "saved.dwg", "saved.dxf", "render.dwg"] {
        assert_eq!(standard_fonts(&dir.path().join(name)), expected, "{name}");
    }
}
