//! Host bridge for explicit vector-PDF materialization (`cad.importPdf` & `doc.saveAs`).
//! All writes flow through `writeback::publish_document_checked` + `drawing::validation::verify`.

use std::path::Path;

use acadrust::{CadDocument, DxfVersion};
use serde_json::{json, Map, Value};

use crate::pdf_curves::PdfCurveMode;
use crate::pdf_images::PdfImageMode;
use crate::pdf_ingest::{load_single_pdf_page_for_export_with_mode, PdfScaleMode};
use crate::writeback::{publish_document_checked, PublishMode};

/// Hybrid scanned-underlay heuristic: refuse silent DXF creation when more than half the sheet
/// is covered by raster imagery and fewer than this many vector entities sit on top (e.g. only
/// a border or e-stamp). Callers may opt in with `{ allowPartialHybrid: true }`.
pub(super) const HYBRID_STAMP_MAX_VECTORS: usize = 500;

fn parse_scale_mode(opts: Option<&Map<String, Value>>) -> Result<PdfScaleMode, String> {
    let Some(raw) = opts.and_then(|o| o.get("scale")) else {
        return Ok(PdfScaleMode::Auto);
    };
    if raw.is_null() {
        return Ok(PdfScaleMode::Auto);
    }
    if let Some(s) = raw.as_str() {
        return match s.trim().to_ascii_lowercase().as_str() {
            "" | "auto" => Ok(PdfScaleMode::Auto),
            "paper" => Ok(PdfScaleMode::Paper),
            other => Err(format!(
                "InvalidArgs: importPdf scale must be 'auto', 'paper', or a positive number (got '{other}')"
            )),
        };
    }
    if let Some(n) = raw.as_f64() {
        if n.is_finite() && n > 0.0 && n <= 1_000_000.0 {
            return Ok(PdfScaleMode::Fixed(n));
        }
    }
    Err("InvalidArgs: importPdf scale must be 'auto', 'paper', or a positive finite number".to_owned())
}

fn parse_curve_mode(opts: Option<&Map<String, Value>>) -> Result<PdfCurveMode, String> {
    let Some(raw) = opts.and_then(|o| o.get("curveMode").or_else(|| o.get("curve_mode"))) else {
        return Ok(PdfCurveMode::Native);
    };
    if raw.is_null() {
        return Ok(PdfCurveMode::Native);
    }
    match raw.as_str().map(|s| s.trim().to_ascii_lowercase()) {
        Some(ref s) if s.is_empty() || s == "native" => Ok(PdfCurveMode::Native),
        Some(ref s) if s == "biarc" => Ok(PdfCurveMode::Biarc),
        _ => Err("InvalidArgs: importPdf curveMode must be 'native' or 'biarc'".to_owned()),
    }
}

fn parse_recover_mode(opts: Option<&Map<String, Value>>) -> Result<bool, String> {
    let Some(raw) = opts.and_then(|o| o.get("mode")) else {
        return Ok(false);
    };
    if raw.is_null() {
        return Ok(false);
    }
    match raw.as_str().map(|s| s.trim().to_ascii_lowercase()) {
        Some(ref s) if s.is_empty() || s == "visual" => Ok(false),
        Some(ref s) if s == "recover" => Ok(true),
        _ => Err("InvalidArgs: importPdf mode must be 'visual' or 'recover'".to_owned()),
    }
}

fn parse_image_mode(opts: Option<&Map<String, Value>>) -> Result<PdfImageMode, String> {
    let Some(raw) = opts.and_then(|o| o.get("images")) else {
        return Ok(PdfImageMode::Sidecar);
    };
    if raw.is_null() {
        return Ok(PdfImageMode::Sidecar);
    }
    match raw.as_str().map(|s| s.trim().to_ascii_lowercase()) {
        Some(ref s) if s.is_empty() || s == "sidecar" => Ok(PdfImageMode::Sidecar),
        Some(ref s) if s == "skip" => Ok(PdfImageMode::Skip),
        _ => Err("InvalidArgs: importPdf images must be 'sidecar' or 'skip'".to_owned()),
    }
}

fn parse_allow_partial_hybrid(opts: Option<&Map<String, Value>>) -> bool {
    opts.and_then(|o| {
        o.get("allowPartialHybrid")
            .or_else(|| o.get("allow_partial_hybrid"))
    })
    .and_then(Value::as_bool)
    .unwrap_or(false)
}

fn parse_page_1based(opts: Option<&Map<String, Value>>) -> Result<usize, String> {
    let Some(raw) = opts.and_then(|o| o.get("page")) else {
        return Ok(1);
    };
    if raw.is_null() {
        return Ok(1);
    }
    let Some(n) = raw.as_u64() else {
        return Err("InvalidArgs: importPdf page must be a positive 1-based integer".to_owned());
    };
    let page = usize::try_from(n).unwrap_or(0);
    if page == 0 {
        return Err("InvalidArgs: importPdf page must be >= 1".to_owned());
    }
    Ok(page)
}

fn vlm_handoff_error(code: &str, message: &str, detail: Value) -> String {
    json!({
        "code": code,
        "name": "CoachError",
        "message": message,
        "detail": detail,
    })
    .to_string()
}

pub(super) fn import_pdf_in_process(
    pdf_path: &Path,
    out_path: &Path,
    opts: Option<&Map<String, Value>>,
) -> Result<Value, String> {
    let out_str = out_path.to_string_lossy();
    let (target, format) = crate::drawing::new_target(&out_str)?;
    let page = parse_page_1based(opts)?;
    let scale_mode = parse_scale_mode(opts)?;
    let curve_mode = parse_curve_mode(opts)?;
    let recover = parse_recover_mode(opts)?;
    let image_mode = parse_image_mode(opts)?;
    let allow_partial = parse_allow_partial_hybrid(opts);

    let mut outcome = load_single_pdf_page_for_export_with_mode(
        pdf_path,
        page,
        scale_mode,
        curve_mode,
        image_mode == PdfImageMode::Sidecar,
    )
    .map_err(|e| e.to_string())?;
    let is_hybrid_stamp_only =
        outcome.has_raster_underlay && outcome.vector_entities < HYBRID_STAMP_MAX_VECTORS;
    let handoff = outcome.is_raster_only || is_hybrid_stamp_only;
    let detail = json!({
        "handoff_to_vlm": handoff,
        "page": outcome.page_1based,
        "page_count": outcome.page_count,
        "vector_entities": outcome.vector_entities,
        "text_entities": outcome.text_entities,
        "raster_images": outcome.raster_images,
        "raster_coverage_ratio": outcome.raster_coverage_ratio,
        "has_raster_underlay": outcome.has_raster_underlay,
        "is_raster_only": outcome.is_raster_only,
        "stroked_text_suspected": outcome.stroked_text_suspected,
        "unsupported_shadings": outcome.unsupported_shadings,
        "unsupported_patterns": outcome.unsupported_patterns,
        "scale_ratio": outcome.scale_ratio,
        "scale_source": outcome.scale_source,
        "is_nts": outcome.is_nts,
        "truncated_entities": outcome.truncated_entities,
    });
    if outcome.is_raster_only && !allow_partial {
        return Err(vlm_handoff_error(
            "RASTER_ONLY_HANDOFF_TO_VLM",
            "PDF page contains only raster imagery with no vector paths or text; inspect it directly with a multimodal VLM instead of converting to CAD.",
            detail,
        ));
    }
    if is_hybrid_stamp_only && !allow_partial {
        return Err(vlm_handoff_error(
            "HYBRID_RASTER_HANDOFF_TO_VLM",
            "PDF page has a high-coverage scanned raster underlay with sparse vector overlays (e.g. stamps/border); hand it to a VLM or pass { allowPartialHybrid: true } to export vectors only.",
            detail,
        ));
    }

    let recover_report = if recover {
        Some(crate::cad_recover::merge_collinear_dashed_lines(&mut outcome.doc))
    } else {
        None
    };
    let stroked_text_rois = if outcome.stroked_text_suspected {
        crate::cad_recover::cluster_stroked_text_rois(
            &outcome.doc,
            outcome.scale_ratio.unwrap_or(1.0),
        )
    } else {
        Vec::new()
    };

    let image_report = if image_mode == PdfImageMode::Sidecar && !outcome.images.is_empty() {
        crate::pdf_images::write_sidecar_images_and_attach(
            &mut outcome.doc,
            &outcome.images,
            &outcome.entity_stream_order,
            out_path,
            outcome.coord_scale,
        )
        .map_err(|e| e.to_string())?
    } else {
        crate::pdf_images::PdfImageExportReport {
            skipped_images: outcome.raster_images,
            ..Default::default()
        }
    };
    let skipped_raster_images = outcome
        .skipped_raster_images
        .saturating_add(image_report.skipped_images);

    let doc = outcome.doc;
    let is_dwg = format == "dwg";
    publish_document_checked(
        target,
        is_dwg,
        PublishMode::CreateNew,
        None,
        &doc,
        |read| crate::drawing::validation::verify(&doc, read),
    )?;

    Ok(json!({
        "ok": true,
        "out_path": out_str,
        "format": format,
        "version": "AC1027",
        "page": outcome.page_1based,
        "page_count": outcome.page_count,
        "insertion_units": doc.header.insertion_units,
        "scale_ratio": outcome.scale_ratio,
        "scale_source": outcome.scale_source,
        "is_nts": outcome.is_nts,
        "vector_entities": outcome.vector_entities,
        "text_entities": outcome.text_entities,
        "raster_images": outcome.raster_images,
        "exported_images": image_report.exported_images,
        "unique_image_files": image_report.unique_files,
        "skipped_raster_images": skipped_raster_images,
        "image_sidecar_dir": image_report.sidecar_dir,
        "raster_coverage_ratio": outcome.raster_coverage_ratio,
        "has_raster_underlay": outcome.has_raster_underlay,
        "stroked_text_suspected": outcome.stroked_text_suspected,
        "unsupported_shadings": outcome.unsupported_shadings,
        "unsupported_patterns": outcome.unsupported_patterns,
        "stroked_text_rois": stroked_text_rois,
        "recover_report": recover_report,
        "mode": if recover { "recover" } else { "visual" },
        "handoff_to_vlm": handoff,
        "truncated_entities": outcome.truncated_entities,
    }))
}

pub(super) fn save_doc_as_in_process(
    cached: &crate::doc_loader::CachedCadDoc,
    src_path: &Path,
    out_path: &Path,
    opts: Option<&Map<String, Value>>,
) -> Result<Value, String> {
    let out_str = out_path.to_string_lossy();
    let (target, format) = crate::drawing::new_target(&out_str)?;
    let is_pdf = src_path
        .extension()
        .and_then(|s| s.to_str())
        .is_some_and(|e| e.eq_ignore_ascii_case("pdf"));
    let allow_partial = parse_allow_partial_hybrid(opts);
    if is_pdf && cached.probe.pdf_is_raster_only && !allow_partial {
        return Err(vlm_handoff_error(
            "RASTER_ONLY_HANDOFF_TO_VLM",
            "Opened PDF is raster-only with no vector paths or text; hand it to a multimodal VLM instead of exporting to CAD.",
            json!({
                "handoff_to_vlm": true,
                "is_raster_only": true,
                "raster_images": cached.probe.pdf_raster_images,
                "raster_coverage_ratio": cached.probe.pdf_raster_coverage_ratio,
            }),
        ));
    }

    let mut doc: CadDocument = (*cached.doc).clone();
    if is_pdf {
        doc.version = DxfVersion::AC1027;
    }
    let is_dwg = format == "dwg";
    let mut degraded: Vec<String> = Vec::new();
    let allow = opts.and_then(|o| o.get("allow_lossy")).and_then(Value::as_bool).unwrap_or(false);
    let preflight = crate::writeback::prepare_document_for_write(
        &mut doc,
        target,
        crate::writeback::PreflightOptions { is_dwg_out: is_dwg, has_non_ascii_additions: false, allow_lossy_dwg: allow, strict_lossless: false },
        &mut degraded,
    ).map_err(|e| format!("PREFLIGHT {e}"))?;
    let mut issues = Vec::new();
    let mut old = String::new();
    let mut lossy = 0;
    crate::writeback::publish_document_checked_typed(
        target,
        is_dwg,
        PublishMode::CreateNew,
        None,
        &doc,
        |read| {
            old = crate::drawing::validation::verify(&doc, read).err().unwrap_or_default();
            let report = crate::writeback::writeback_fidelity_report(&doc, read);
            lossy = report.lossy_entities_count;
            issues = report.issues;
            if let Err(e) = crate::writeback::verify_doc_settings(&doc, read) { issues.push(format!("doc_settings({e})")); }
            let mut n = 0;
            for e in doc.entities() {
                let Some(b) = read.get_entity(e.common().handle) else { continue };
                let (x, y) = (e.common(), b.common());
                let mut why = Vec::new();
                if x.owner_handle != y.owner_handle { why.push("owner".to_owned()); }
                if x.layer != y.layer { why.push(format!("layer {} {}", x.layer, y.layer)); }
                if x.color != y.color { why.push(format!("color {:?} {:?}", x.color, y.color)); }
                if x.color_name != y.color_name { why.push(format!("color_name {:?} {:?}", x.color_name, y.color_name)); }
                if x.line_weight != y.line_weight { why.push(format!("weight {:?} {:?}", x.line_weight, y.line_weight)); }
                if x.invisible != y.invisible { why.push("invisible".into()); }
                if x.transparency != y.transparency { why.push(format!("transparency {:?} {:?}", x.transparency, y.transparency)); }
                if x.linetype != y.linetype { why.push(format!("linetype {:?} {:?}", x.linetype, y.linetype)); }
                if x.linetype_scale != y.linetype_scale { why.push("ltscale".into()); }
                if x.material_handle != y.material_handle { why.push(format!("material {:?} {:?}", x.material_handle, y.material_handle)); }
                if x.xdictionary_handle != y.xdictionary_handle { why.push(format!("xdict {:?} {:?}", x.xdictionary_handle, y.xdictionary_handle)); }
                if x.reactors != y.reactors { why.push(format!("reactors {} {}", x.reactors.len(), y.reactors.len())); }
                if !crate::writeback::same_entity_geometry(&doc, read, e, b) { why.push("geometry".into()); }
                if !crate::writeback::same_attributes(e, b) { why.push("attributes".into()); }
                if !why.is_empty() {
                    n += 1;
                    if n <= 12 {
                        issues.push(format!("   {} {:X}: {}", crate::dxftype_name(e), x.handle.value(), why.join("; ")));
                        issues.extend(field_changes(&format!("{e:#?}"), &format!("{b:#?}")));
                    }
                }
            }
            for l in doc.layers.iter() {
                if let Some(m) = read.layers.get(&l.name) {
                    let changed = field_changes(&format!("{l:#?}"), &format!("{m:#?}"));
                    if !changed.is_empty() { issues.push(format!("   LAYER {}", l.name)); issues.extend(changed); }
                }
            }
            for r in doc.block_records.iter() {
                match read.block_records.iter().find(|x| x.handle == r.handle) {
                    None => issues.push(format!("   BLOCK {} {:?} gone", r.name, r.handle)),
                    Some(x) if x.name != r.name || x.flags.anonymous != r.flags.anonymous =>
                        issues.push(format!("   BLOCK {} {} -> {} {}", r.name, r.flags.anonymous, x.name, x.flags.anonymous)),
                    _ => {}
                }
            }
            Ok(())
        },
    )
    .map_err(|e| format!("PUBLISH {e}"))?;
    Ok(json!({
        "ok": true,
        "out_path": out_str,
        "format": format,
        "version": format!("{:?}", doc.version),
        "insertion_units": doc.header.insertion_units,
        "entity_count": doc.entities().count(),
        "old_check": old, "degraded": degraded, "issues": issues, "lossy": lossy,
        "omitted": preflight.omitted_arch_records, "warnings": preflight.write_warnings,
    }))
}

/// Lines of the debug text that differ, with the line before them when it names the field.
fn field_changes(a: &str, b: &str) -> Vec<String> {
    let (x, y): (Vec<&str>, Vec<&str>) = (a.lines().collect(), b.lines().collect());
    if x.len() != y.len() {
        let only = |p: &[&str], q: &[&str]| p.iter().filter(|l| !q.contains(l)).take(8).map(|l| l.trim().to_owned()).collect::<Vec<_>>().join(" ");
        return vec![format!("       lines {} {}: before [{}] after [{}]", x.len(), y.len(), only(&x, &y), only(&y, &x))];
    }
    (0..x.len()).filter(|&i| x[i] != y[i]).take(10)
        .map(|i| format!("       {} | {} -> {}", if i > 0 { x[i - 1].trim() } else { "" }, x[i].trim(), y[i].trim())).collect()
}
