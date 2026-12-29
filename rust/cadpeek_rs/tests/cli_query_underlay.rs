#![cfg(feature = "cli")]
//! `query` and `inspect` take the size of an attached page from its file, and `query` names the
//! underlays whose file is missing.
use acadrust::entities::{Underlay, UnderlayType};
use acadrust::objects::{ObjectType, UnderlayDefinition};
use acadrust::types::Vector3;
use acadrust::{CadDocument, DxfWriter, EntityType};
use serde_json::json;
use std::path::Path;

#[path = "support/bounded_cli.rs"]
mod bounded_cli;
use bounded_cli::{hermetic_tempdir, path_str, run_json};

#[test]
fn query_reports_the_unknown_extent_of_an_unclipped_underlay_280() {
    let dir = hermetic_tempdir();
    let source = Path::new(env!("CARGO_MANIFEST_DIR"))
        .join("../../tests/fixtures/public_dwgs/sample_AC1018.dwg");
    let drawing = dir.path().join("sample.dwg");
    std::fs::copy(source, &drawing).expect("copy the sample");
    let out = run_json(
        &["query", path_str(&drawing), "--type", "UNDERLAY", "--json"],
        dir.path(),
        "query",
    );
    assert_eq!(out["entities"].as_array().map(Vec::len), Some(1), "{out}");
    let bbox = &out["entities"][0]["bbox"];
    assert_eq!((&bbox[0], &bbox[1]), (&bbox[2], &bbox[3]), "only the insertion point is stored");
    assert_eq!(out["degraded"], json!(true), "{out}");
    let reasons = out["degraded_reasons"].as_array().expect("reasons");
    assert!(reasons.contains(&json!("underlay_extent_unknown(1)")), "{reasons:?}");
}

/// One empty page of 2 by 1 inches.
fn write_page(path: &Path) {
    let objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 144 72] >>",
    ];
    let mut pdf = "%PDF-1.4\n".to_owned();
    let mut table = "xref\n0 4\n0000000000 65535 f \n".to_owned();
    for (i, object) in objects.iter().enumerate() {
        table += &format!("{:010} 00000 n \n", pdf.len());
        pdf += &format!("{} 0 obj\n{object}\nendobj\n", i + 1);
    }
    let start = pdf.len();
    pdf += &format!("{table}trailer\n<< /Size 4 /Root 1 0 R >>\nstartxref\n{start}\n%%EOF\n");
    std::fs::write(path, pdf).expect("write the page");
}

#[test]
fn query_and_inspect_give_the_size_of_an_attached_page_280() {
    let dir = hermetic_tempdir();
    write_page(&dir.path().join("site.pdf"));
    let mut doc = CadDocument::new();
    let handle = doc.allocate_handle();
    let mut definition = UnderlayDefinition::pdf("site.pdf", "1");
    definition.handle = handle;
    doc.objects.insert(handle, ObjectType::UnderlayDefinition(definition));
    let mut page = Underlay::at_point(UnderlayType::Pdf, Vector3::new(10.0, 20.0, 0.0));
    page.definition_handle = handle;
    page.set_scale(2.0);
    doc.add_entity(EntityType::Underlay(page)).expect("attach the page");
    let drawing = dir.path().join("plan.dxf");
    DxfWriter::new(&doc).write_to_file(&drawing).expect("write the drawing");

    let args = ["query", path_str(&drawing), "--type", "UNDERLAY", "--json"];
    let out = run_json(&args, dir.path(), "query");
    assert_eq!(out["entities"][0]["bbox"], json!([10.0, 20.0, 14.0, 22.0]), "{out}");
    assert!(!out.to_string().contains("underlay_extent_unknown"), "{out}");
    let out = run_json(&["inspect", path_str(&drawing), "--json"], dir.path(), "inspect");
    let bbox = &out["inspect"]["bbox"];
    let corners = [&bbox["xmin"], &bbox["ymin"], &bbox["xmax"], &bbox["ymax"]];
    assert_eq!(corners.map(|v| v.as_f64()), [10.0, 20.0, 14.0, 22.0].map(Some), "{out}");
}
