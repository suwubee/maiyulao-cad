//! Pure Euclidean 2D segment relation analysis (`doc.segmentRelations(opts)`):
//! - Optional bbox clipping (`Liang-Barsky`),
//! - Short-cap separation (`length <= max_cap_len`),
//! - Same-layer collinear overlap deduplication (`<= collinear_tol`),
//! - Opposite-face parallel pairing across an explicit distance band (`[min_gap, max_gap]`),
//! - Cross-layer proximity matching (`against_layers`, within `against_max_gap`).
//!
//! Pairing and cross-layer matching measure the perpendicular distance pointwise inside the
//! projected overlap of two near-parallel segments and credit only the length where that
//! distance stays inside the band, never an endpoint average of the whole partner segment.
//!
//! Completely domain-agnostic: zero hardcoded layer names or physical thickness heuristics.

use super::doc_handle::{parse_bbox_opt, parse_string_list};
use super::geometry_audit::{extract_segments, scene_bbox, FlatSegment};
use crate::scene_ir::NormalizedScene;
use crate::CadError;
use rstar::primitives::{GeomWithData, Rectangle};
use rstar::{RTree, AABB};
use serde_json::{json, Map, Value};
use std::cmp::Ordering;
use std::collections::{BTreeMap, HashSet};

/// Two segments share a stretch only when it is longer than this.
const MIN_STRETCH: f64 = 1e-9;

/// A segment of length `len` that runs from `a` to `b` along `(ux, uy)`.
#[derive(Debug, Clone)]
struct SegVec {
    layer: String,
    layer_low: String,
    a: [f64; 2],
    b: [f64; 2],
    ux: f64,
    uy: f64,
    len: f64,
}

#[derive(Debug, Clone)]
struct RelationsCfg {
    target_layers: HashSet<String>,
    against_layers: HashSet<String>,
    bbox: Option<[f64; 4]>,
    parallel_gap: Option<[f64; 2]>,
    max_cap_len: f64,
    collinear_tol: f64,
    cos_tol: f64,
    against_max_gap: f64,
    same_layer_only: bool,
}

#[derive(Debug, Clone, Default)]
struct LayerAccum {
    raw_count: usize,
    raw_len: f64,
    short_cap_count: usize,
    short_cap_len: f64,
    main_count: usize,
    main_len: f64,
    unique_count: usize,
    unique_len: f64,
    paired_face_len: f64,
    against_matched_len: f64,
}

struct UnionFind {
    parent: Vec<usize>,
}

impl UnionFind {
    fn new(n: usize) -> Self {
        Self {
            parent: (0..n).collect(),
        }
    }

    fn find(&mut self, mut x: usize) -> usize {
        while self.parent[x] != x {
            let p = self.parent[x];
            self.parent[x] = self.parent[p];
            x = p;
        }
        x
    }

    fn union(&mut self, a: usize, b: usize) {
        let ra = self.find(a);
        let rb = self.find(b);
        if ra != rb {
            self.parent[rb] = ra;
        }
    }
}

fn parse_nonneg_f64(opts: &Map<String, Value>, key: &str) -> Result<Option<f64>, CadError> {
    let Some(val) = opts.get(key) else {
        return Ok(None);
    };
    if val.is_null() {
        return Ok(None);
    }
    let Some(v) = val.as_f64().filter(|x| x.is_finite() && *x >= 0.0) else {
        return Err(CadError::invalid_args(format!(
            "segmentRelations: '{key}' must be a finite non-negative number"
        )));
    };
    Ok(Some(v))
}

fn parse_parallel_gap(opts: &Map<String, Value>) -> Result<Option<[f64; 2]>, CadError> {
    let Some(val) = opts.get("parallel_gap") else {
        return Ok(None);
    };
    if val.is_null() {
        return Ok(None);
    }
    let Some(arr) = val.as_array().filter(|a| a.len() == 2) else {
        return Err(CadError::invalid_args(
            "segmentRelations: 'parallel_gap' must be [min_gap, max_gap]",
        ));
    };
    let (Some(lo), Some(hi)) = (arr[0].as_f64(), arr[1].as_f64()) else {
        return Err(CadError::invalid_args(
            "segmentRelations: 'parallel_gap' entries must be numeric",
        ));
    };
    if !lo.is_finite() || !hi.is_finite() || lo < 0.0 || hi < lo {
        return Err(CadError::invalid_args(
            "segmentRelations: 'parallel_gap' requires 0 <= min_gap <= max_gap",
        ));
    }
    Ok(Some([lo, hi]))
}

fn parse_cfg(
    opts: Option<&Map<String, Value>>,
    scene: &NormalizedScene,
) -> Result<RelationsCfg, CadError> {
    let empty_map = Map::new();
    let o = opts.unwrap_or(&empty_map);
    let diag = scene_bbox(scene)
        .map(|b| (b[2] - b[0]).hypot(b[3] - b[1]))
        .filter(|d| d.is_finite() && *d > 0.0)
        .unwrap_or(1000.0);
    let default_tol = (diag * 1e-6).clamp(1e-4, 0.25);

    let target_layers: HashSet<String> =
        parse_string_list(o.get("layer").or_else(|| o.get("layers")))
            .into_iter()
            .map(|s| s.to_ascii_lowercase())
            .collect();
    let against_layers: HashSet<String> =
        parse_string_list(o.get("against_layer").or_else(|| o.get("against_layers")))
            .into_iter()
            .map(|s| s.to_ascii_lowercase())
            .collect();
    let bbox = parse_bbox_opt(o.get("bbox")).map_err(CadError::invalid_args)?;
    let parallel_gap = parse_parallel_gap(o)?;
    let max_cap_len = parse_nonneg_f64(o, "max_cap_len")?.unwrap_or(0.0);
    let collinear_tol = parse_nonneg_f64(o, "collinear_tol")?
        .filter(|&v| v > 0.0)
        .unwrap_or(default_tol);
    let angle_deg = parse_nonneg_f64(o, "angle_tol_deg")?.unwrap_or(2.0).clamp(0.01, 45.0);
    let against_max_gap = parse_nonneg_f64(o, "against_max_gap")?
        .unwrap_or_else(|| parallel_gap.map_or(collinear_tol, |g| g[1]));
    let same_layer_only = o
        .get("same_layer_only")
        .and_then(Value::as_bool)
        .unwrap_or(false);

    Ok(RelationsCfg {
        target_layers,
        against_layers,
        bbox,
        parallel_gap,
        max_cap_len,
        collinear_tol,
        cos_tol: angle_deg.to_radians().cos(),
        against_max_gap,
        same_layer_only,
    })
}

fn clip_segment_bbox(
    a: [f64; 2],
    b: [f64; 2],
    bbox: [f64; 4],
) -> Option<([f64; 2], [f64; 2])> {
    let xmin = bbox[0].min(bbox[2]);
    let ymin = bbox[1].min(bbox[3]);
    let xmax = bbox[0].max(bbox[2]);
    let ymax = bbox[1].max(bbox[3]);
    let dx = b[0] - a[0];
    let dy = b[1] - a[1];
    let mut t0 = 0.0_f64;
    let mut t1 = 1.0_f64;
    let checks = [(-dx, a[0] - xmin), (dx, xmax - a[0]), (-dy, a[1] - ymin), (dy, ymax - a[1])];
    for (p, q) in checks {
        if p.abs() <= 1e-12 {
            if q < -1e-9 {
                return None;
            }
        } else {
            let r = q / p;
            if p < 0.0 {
                t0 = t0.max(r);
            } else {
                t1 = t1.min(r);
            }
            if t0 > t1 {
                return None;
            }
        }
    }
    let ca = [a[0] + t0 * dx, a[1] + t0 * dy];
    let cb = [a[0] + t1 * dx, a[1] + t1 * dy];
    ((cb[0] - ca[0]).hypot(cb[1] - ca[1]) > 1e-12).then_some((ca, cb))
}

fn make_seg_vec(s: &FlatSegment, bbox: Option<[f64; 4]>) -> Option<SegVec> {
    // The ends go in a fixed order, so that no result depends on which end was drawn first.
    let backwards = (s.x2, s.y2) < (s.x1, s.y1);
    let (p, q) = ([s.x1, s.y1], [s.x2, s.y2]);
    let (p, q) = if backwards { (q, p) } else { (p, q) };
    let (a, b) = match bbox {
        Some(bb) => clip_segment_bbox(p, q, bb)?,
        None => (p, q),
    };
    let dx = b[0] - a[0];
    let dy = b[1] - a[1];
    let len = dx.hypot(dy);
    if len <= 1e-12 || !len.is_finite() {
        return None;
    }
    Some(SegVec {
        layer: s.layer.clone(),
        layer_low: s.layer.to_ascii_lowercase(),
        a,
        b,
        ux: dx / len,
        uy: dy / len,
        len,
    })
}

fn build_rtree(segs: &[SegVec], pad: f64) -> RTree<GeomWithData<Rectangle<[f64; 2]>, usize>> {
    let items: Vec<_> = segs
        .iter()
        .enumerate()
        .map(|(idx, s)| {
            let x0 = s.a[0].min(s.b[0]) - pad;
            let y0 = s.a[1].min(s.b[1]) - pad;
            let x1 = s.a[0].max(s.b[0]) + pad;
            let y1 = s.a[1].max(s.b[1]) + pad;
            GeomWithData::new(Rectangle::from_corners([x0, y0], [x1, y1]), idx)
        })
        .collect();
    RTree::bulk_load(items)
}

fn envelope(s: &SegVec, pad: f64) -> AABB<[f64; 2]> {
    AABB::from_corners(
        [s.a[0].min(s.b[0]) - pad, s.a[1].min(s.b[1]) - pad],
        [s.a[0].max(s.b[0]) + pad, s.a[1].max(s.b[1]) + pad],
    )
}

fn merged_intervals(mut ivs: Vec<(f64, f64)>) -> Vec<(f64, f64)> {
    ivs.sort_by(|a, b| a.0.total_cmp(&b.0).then_with(|| a.1.total_cmp(&b.1)));
    let mut out: Vec<(f64, f64)> = Vec::with_capacity(ivs.len());
    for (s, e) in ivs {
        match out.last_mut() {
            Some(cur) if s <= cur.1 => cur.1 = cur.1.max(e),
            _ => out.push((s, e)),
        }
    }
    out
}

fn sum_intervals(ivs: Vec<(f64, f64)>) -> f64 {
    merged_intervals(ivs)
        .into_iter()
        .map(|(s, e)| (e - s).max(0.0))
        .sum()
}

fn project_to_line(p: [f64; 2], origin: [f64; 2], ux: f64, uy: f64) -> (f64, f64) {
    let dx = p[0] - origin[0];
    let dy = p[1] - origin[1];
    let along = dx * ux + dy * uy;
    let perp = (-dx * uy + dy * ux).abs();
    (along, perp)
}

/// The stretch of `u` that `v` runs alongside, and how far from the line of `u` it is at the
/// farther end of that stretch. What `v` does beyond `u` has no part in it.
fn shared_stretch(u: &SegVec, v: &SegVec, cos_tol: f64) -> Option<((f64, f64), f64)> {
    if (u.ux * v.ux + u.uy * v.uy).abs() < cos_tol {
        return None;
    }
    // Along `u` from its start, and to its left: `v` may change sides on the way.
    let seen_from_u = |p: [f64; 2]| {
        let (dx, dy) = (p[0] - u.a[0], p[1] - u.a[1]);
        (dx * u.ux + dy * u.uy, dy * u.ux - dx * u.uy)
    };
    let ((v0, d0), (v1, d1)) = (seen_from_u(v.a), seen_from_u(v.b));
    let (t0, t1) = (v0.min(v1).max(0.0), v0.max(v1).min(u.len));
    if t1 - t0 <= MIN_STRETCH {
        return None;
    }
    let distance_at = |t: f64| (d0 + (d1 - d0) * (t - v0) / (v1 - v0)).abs();
    Some(((t0, t1), distance_at(t0).max(distance_at(t1))))
}

/// Longest first; segments of one length go by where they are, not by when they were drawn.
fn longest_first(a: &SegVec, b: &SegVec) -> Ordering {
    let ends = |s: &SegVec| [s.a[0], s.a[1], s.b[0], s.b[1]];
    b.len
        .total_cmp(&a.len)
        .then_with(|| {
            ends(a)
                .into_iter()
                .zip(ends(b))
                .map(|(x, y)| x.total_cmp(&y))
                .find(|order| order.is_ne())
                .unwrap_or(Ordering::Equal)
        })
        .then_with(|| a.layer.cmp(&b.layer))
}

/// Add to `kept` the parts of `seg` outside the `covered` stretches.
fn push_uncovered(seg: &SegVec, covered: Vec<(f64, f64)>, kept: &mut Vec<SegVec>) {
    if covered.is_empty() {
        kept.push(seg.clone());
        return;
    }
    let point = |t: f64| [seg.a[0] + t * seg.ux, seg.a[1] + t * seg.uy];
    let mut from = 0.0;
    for (start, end) in merged_intervals(covered).into_iter().chain([(seg.len, seg.len)]) {
        if start - from > MIN_STRETCH {
            kept.push(SegVec {
                a: point(from),
                b: point(start),
                len: start - from,
                ..seg.clone()
            });
        }
        from = end;
    }
}

/// Whether the shorter of two segments lies on the line of the longer one and meets it, with
/// no more than `collinear_tol` between them.
fn continues(a: &SegVec, b: &SegVec, cfg: &RelationsCfg) -> bool {
    let tol = cfg.collinear_tol;
    let (long, short) = if a.len >= b.len { (a, b) } else { (b, a) };
    let (t0, d0) = project_to_line(short.a, long.a, long.ux, long.uy);
    let (t1, d1) = project_to_line(short.b, long.a, long.ux, long.uy);
    a.layer_low == b.layer_low
        && (a.ux * b.ux + a.uy * b.uy).abs() >= cfg.cos_tol
        && d0.max(d1) <= tol
        && t0.min(t1) <= long.len + tol
        && t0.max(t1) >= -tol
}

/// Count the lines that the kept stretches make up. Stretches that continue each other count
/// as one line; that joins them in the count only, a gap between them adds no length.
fn count_lines(kept: &[SegVec], cfg: &RelationsCfg, by_layer: &mut BTreeMap<String, LayerAccum>) {
    let tree = build_rtree(kept, cfg.collinear_tol);
    let mut lines = UnionFind::new(kept.len());
    for (i, seg) in kept.iter().enumerate() {
        for entry in tree.locate_in_envelope_intersecting(envelope(seg, cfg.collinear_tol)) {
            let j = entry.data;
            if j > i && continues(seg, &kept[j], cfg) {
                lines.union(i, j);
            }
        }
    }
    for (i, seg) in kept.iter().enumerate() {
        if lines.find(i) == i {
            by_layer.entry(seg.layer.clone()).or_default().unique_count += 1;
        }
    }
}

/// Keep every line once: a stretch goes when it runs within `collinear_tol` of a segment that
/// is already kept. So nothing goes for the sake of a line that went itself, however long the
/// chain of close neighbours, and what is kept is never longer than what was drawn.
fn deduplicate_collinear(main: &[SegVec], cfg: &RelationsCfg) -> Vec<SegVec> {
    let mut order: Vec<usize> = (0..main.len()).collect();
    order.sort_by(|&i, &j| longest_first(&main[i], &main[j]));
    let tree = build_rtree(main, cfg.collinear_tol);
    let mut unique: Vec<SegVec> = Vec::with_capacity(main.len());
    // Where the kept stretches of each segment are in `unique`.
    let mut kept_of = vec![(0usize, 0usize); main.len()];
    for idx in order {
        let seg = &main[idx];
        let mut covered = Vec::new();
        for entry in tree.locate_in_envelope_intersecting(envelope(seg, cfg.collinear_tol)) {
            let (from, to) = kept_of[entry.data];
            for other in unique[from..to].iter().filter(|k| k.layer_low == seg.layer_low) {
                if let Some((stretch, distance)) = shared_stretch(seg, other, cfg.cos_tol) {
                    if distance <= cfg.collinear_tol {
                        covered.push(stretch);
                    }
                }
            }
        }
        let first = unique.len();
        push_uncovered(seg, covered, &mut unique);
        kept_of[idx] = (first, unique.len());
    }
    unique
}

/// Signed perpendicular offset of `p` from the support line through `origin` with unit
/// direction `(ux, uy)`, measured along the left normal `(-uy, ux)`.
fn signed_offset(p: [f64; 2], origin: [f64; 2], ux: f64, uy: f64) -> f64 {
    -(p[0] - origin[0]) * uy + (p[1] - origin[1]) * ux
}

/// Shortest along-axis length credited as a real overlap or band match; shorter spans are
/// single-point contacts produced by floating-point rounding.
const MIN_MATCH_LEN: f64 = 1e-9;
/// Relative slope below which an offset function is treated as constant (exactly parallel).
const FLAT_SLOPE_REL: f64 = 1e-12;

/// Sub-interval of `span = [t0, t1]` on which the affine offset `s(t)` (with
/// `offsets = [s(t0), s(t1)]`) stays inside the closed `band = [lo, hi]`. Touching the band at
/// a single point is not a match.
fn affine_band_interval(span: [f64; 2], offsets: [f64; 2], band: [f64; 2]) -> Option<(f64, f64)> {
    let ([t0, t1], [s0, s1], [lo, hi]) = (span, offsets, band);
    let ds = s1 - s0;
    let scale = s0.abs().max(s1.abs()).max(1.0);
    let (a, b) = if ds.abs() <= FLAT_SLOPE_REL * scale {
        let s = 0.5 * (s0 + s1);
        if !(lo..=hi).contains(&s) {
            return None;
        }
        (t0, t1)
    } else {
        let dt = t1 - t0;
        let ta = t0 + (lo - s0) / ds * dt;
        let tb = t0 + (hi - s0) / ds * dt;
        (t0.max(ta.min(tb)), t1.min(ta.max(tb)))
    };
    (b - a > MIN_MATCH_LEN).then_some((a, b))
}

/// Portions of `u` (as `[start, end]` offsets from `u`'s lower end along `u`) whose
/// perpendicular distance to the near-parallel segment `v` lies within `[min_gap, max_gap]`.
///
/// The distance is evaluated pointwise inside the actual projected overlap of the two
/// segments: `v`'s signed offset from `u`'s support line is affine in the along-axis
/// parameter, so the matching set is the intersection of that affine function with the
/// two-sided band `min_gap <= |s| <= max_gap` (at most two intervals, e.g. when `v` crosses
/// `u` with a non-zero `min_gap`). Distances at `v`'s endpoints outside the overlap never
/// influence the result.
fn interval_overlap_with_band(
    u: &SegVec,
    v: &SegVec,
    min_gap: f64,
    max_gap: f64,
    cos_tol: f64,
) -> Vec<(f64, f64)> {
    let mut out = Vec::new();
    if (u.ux * v.ux + u.uy * v.uy).abs() < cos_tol {
        return out;
    }
    let (u0, _) = project_to_line(u.a, u.a, u.ux, u.uy);
    let (u1, _) = project_to_line(u.b, u.a, u.ux, u.uy);
    let (ulo, uhi) = (u0.min(u1), u0.max(u1));
    let (tv0, _) = project_to_line(v.a, u.a, u.ux, u.uy);
    let (tv1, _) = project_to_line(v.b, u.a, u.ux, u.uy);
    let dtv = tv1 - tv0;
    if dtv.abs() <= MIN_MATCH_LEN {
        return out;
    }
    let o0 = ulo.max(tv0.min(tv1));
    let o1 = uhi.min(tv0.max(tv1));
    if o1 - o0 <= MIN_MATCH_LEN {
        return out;
    }
    let sv0 = signed_offset(v.a, u.a, u.ux, u.uy);
    let sv1 = signed_offset(v.b, u.a, u.ux, u.uy);
    let offset_at = |t: f64| sv0 + (sv1 - sv0) * ((t - tv0) / dtv);
    let (s_lo, s_hi) = (offset_at(o0), offset_at(o1));
    for band in [[min_gap, max_gap], [-max_gap, -min_gap]] {
        if let Some((a, b)) = affine_band_interval([o0, o1], [s_lo, s_hi], band) {
            out.push((a - ulo, b - ulo));
        }
    }
    out
}

fn evaluate_relations(
    unique: &[SegVec],
    against: &[SegVec],
    cfg: &RelationsCfg,
    by_layer: &mut BTreeMap<String, LayerAccum>,
) {
    let par_pad = cfg.parallel_gap.map_or(0.0, |g| g[1]);
    let unique_tree = build_rtree(unique, par_pad);
    let against_tree = build_rtree(against, cfg.against_max_gap);

    for (i, u) in unique.iter().enumerate() {
        let acc = by_layer.entry(u.layer.clone()).or_default();
        acc.unique_len += u.len;

        if let Some([min_gap, max_gap]) = cfg.parallel_gap {
            let env = AABB::from_corners(
                [u.a[0].min(u.b[0]) - max_gap, u.a[1].min(u.b[1]) - max_gap],
                [u.a[0].max(u.b[0]) + max_gap, u.a[1].max(u.b[1]) + max_gap],
            );
            let mut ivs = Vec::new();
            for entry in unique_tree.locate_in_envelope_intersecting(env) {
                let j = entry.data;
                if j == i || (cfg.same_layer_only && unique[j].layer_low != u.layer_low) {
                    continue;
                }
                ivs.extend(interval_overlap_with_band(
                    u,
                    &unique[j],
                    min_gap,
                    max_gap,
                    cfg.cos_tol,
                ));
            }
            acc.paired_face_len += sum_intervals(ivs).min(u.len);
        }

        if !against.is_empty() {
            let env = AABB::from_corners(
                [
                    u.a[0].min(u.b[0]) - cfg.against_max_gap,
                    u.a[1].min(u.b[1]) - cfg.against_max_gap,
                ],
                [
                    u.a[0].max(u.b[0]) + cfg.against_max_gap,
                    u.a[1].max(u.b[1]) + cfg.against_max_gap,
                ],
            );
            let mut ivs = Vec::new();
            for entry in against_tree.locate_in_envelope_intersecting(env) {
                let a_seg = &against[entry.data];
                ivs.extend(interval_overlap_with_band(
                    u,
                    a_seg,
                    0.0,
                    cfg.against_max_gap,
                    cfg.cos_tol,
                ));
            }
            acc.against_matched_len += sum_intervals(ivs).min(u.len);
        }
    }
}

fn format_layer_json(acc: &LayerAccum) -> Value {
    let dup = (acc.main_len - acc.unique_len).max(0.0);
    let unpaired = (acc.unique_len - acc.paired_face_len).max(0.0);
    let paired_centerline = 0.5 * acc.paired_face_len;
    let unmatched = (acc.unique_len - acc.against_matched_len).max(0.0);
    json!({
        "raw_count": acc.raw_count,
        "raw_len": acc.raw_len,
        "short_cap_count": acc.short_cap_count,
        "short_cap_len": acc.short_cap_len,
        "main_count": acc.main_count,
        "main_len": acc.main_len,
        "unique_count": acc.unique_count,
        "unique_len": acc.unique_len,
        "collinear_dup_len": dup,
        "paired_face_len": acc.paired_face_len,
        "paired_centerline_approx_len": paired_centerline,
        "unpaired_len": unpaired,
        "against_matched_len": acc.against_matched_len,
        "against_unmatched_len": unmatched,
    })
}

fn collect_seg_vecs(
    segs: &[FlatSegment],
    bbox: Option<[f64; 4]>,
    max_cap_len: f64,
    by_layer: Option<&mut BTreeMap<String, LayerAccum>>,
) -> Vec<SegVec> {
    let mut main_segs = Vec::with_capacity(segs.len());
    let mut acc_map = by_layer;
    for fs in segs {
        let Some(sv) = make_seg_vec(fs, bbox) else {
            continue;
        };
        if max_cap_len > 0.0 && sv.len <= max_cap_len {
            if let Some(map) = acc_map.as_deref_mut() {
                let acc = map.entry(sv.layer.clone()).or_default();
                acc.raw_count += 1;
                acc.raw_len += sv.len;
                acc.short_cap_count += 1;
                acc.short_cap_len += sv.len;
            }
        } else {
            if let Some(map) = acc_map.as_deref_mut() {
                let acc = map.entry(sv.layer.clone()).or_default();
                acc.raw_count += 1;
                acc.raw_len += sv.len;
                acc.main_count += 1;
                acc.main_len += sv.len;
            }
            main_segs.push(sv);
        }
    }
    main_segs
}

fn summarize_relations_output(
    main_segs: &[SegVec],
    against_segs: &[SegVec],
    cfg: &RelationsCfg,
    mut by_layer: BTreeMap<String, LayerAccum>,
) -> Value {
    let unique = deduplicate_collinear(main_segs, cfg);
    count_lines(&unique, cfg, &mut by_layer);
    evaluate_relations(&unique, against_segs, cfg, &mut by_layer);

    let mut total = LayerAccum::default();
    let mut layer_rows = Map::new();
    for (name, acc) in &by_layer {
        total.raw_count += acc.raw_count;
        total.raw_len += acc.raw_len;
        total.short_cap_count += acc.short_cap_count;
        total.short_cap_len += acc.short_cap_len;
        total.main_count += acc.main_count;
        total.main_len += acc.main_len;
        total.unique_count += acc.unique_count;
        total.unique_len += acc.unique_len;
        total.paired_face_len += acc.paired_face_len;
        total.against_matched_len += acc.against_matched_len;
        layer_rows.insert(name.clone(), format_layer_json(acc));
    }

    let mut out = match format_layer_json(&total) {
        Value::Object(m) => m,
        _ => Map::new(),
    };
    out.insert("parallel_gap_applied".into(), json!(cfg.parallel_gap));
    out.insert("max_cap_len".into(), json!(cfg.max_cap_len));
    out.insert("collinear_tol".into(), json!(cfg.collinear_tol));
    out.insert("against_max_gap".into(), json!(cfg.against_max_gap));
    out.insert("by_layer".into(), Value::Object(layer_rows));
    Value::Object(out)
}

/// Entry point for `DrawingDoc.segmentRelations(opts?)`.
pub(super) fn eval_segment_relations(
    scene: &NormalizedScene,
    opts: Option<&Map<String, Value>>,
) -> Result<Value, CadError> {
    let cfg = parse_cfg(opts, scene)?;
    let target_flat = extract_segments(scene, &cfg.target_layers);
    let against_flat = if cfg.against_layers.is_empty() {
        Vec::new()
    } else {
        extract_segments(scene, &cfg.against_layers)
    };

    let mut by_layer: BTreeMap<String, LayerAccum> = BTreeMap::new();
    let main_segs = collect_seg_vecs(&target_flat, cfg.bbox, cfg.max_cap_len, Some(&mut by_layer));
    let against_segs = collect_seg_vecs(&against_flat, cfg.bbox, cfg.max_cap_len, None);
    Ok(summarize_relations_output(
        &main_segs,
        &against_segs,
        &cfg,
        by_layer,
    ))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn mock_flat(handle: u64, layer: &str, a: [f64; 2], b: [f64; 2]) -> FlatSegment {
        FlatSegment {
            handle: format!("{handle:X}"),
            layer: layer.to_owned(),
            x1: a[0],
            y1: a[1],
            x2: b[0],
            y2: b[1],
            length: (b[0] - a[0]).hypot(b[1] - a[1]),
        }
    }

    /// Relations of lines `[x1, y1, x2, y2]` on one layer.
    fn relate(lines: &[[f64; 4]]) -> Value {
        let ends = lines.iter().map(|l| ([l[0], l[1]], [l[2], l[3]]));
        let flat: Vec<_> = ends.map(|(a, b)| mock_flat(1, "MAIN", a, b)).collect();
        let cfg = RelationsCfg {
            target_layers: HashSet::new(),
            against_layers: HashSet::new(),
            bbox: None,
            parallel_gap: None,
            max_cap_len: 0.0,
            collinear_tol: 1e-3,
            cos_tol: 2.0_f64.to_radians().cos(),
            against_max_gap: 20.0,
            same_layer_only: false,
        };
        let mut by_layer = BTreeMap::new();
        let main = collect_seg_vecs(&flat, None, 0.0, Some(&mut by_layer));
        summarize_relations_output(&main, &[], &cfg, by_layer)
    }

    fn metric(result: &Value, key: &str) -> f64 {
        result[key].as_f64().unwrap()
    }

    fn reversed(line: [f64; 4]) -> [f64; 4] {
        [line[2], line[3], line[0], line[1]]
    }

    /// Every order the lines can be drawn in.
    fn orders(lines: &[[f64; 4]]) -> Vec<Vec<[f64; 4]>> {
        if lines.is_empty() {
            return vec![Vec::new()];
        }
        let mut all = Vec::new();
        for first in 0..lines.len() {
            let mut rest = lines.to_vec();
            let head = rest.remove(first);
            all.extend(orders(&rest).into_iter().map(|tail| [vec![head], tail].concat()));
        }
        all
    }

    #[test]
    fn unique_length_does_not_depend_on_how_the_lines_were_drawn() {
        let near_start = vec![[0.0, 0.0, 1000.0, 0.0], [0.0, 0.0, 10.0, 0.0005]];
        let gap = vec![[0.0, 0.0, 500.0, 0.0], [500.0009, 0.0, 1000.0, 0.0]];
        let chain: Vec<_> = [0.0, 0.0009, 0.0018, 0.0027, 0.0036]
            .map(|y| [0.0, y, 1000.0, y])
            .to_vec();
        // Drawn twice, drawn again in part, and one that starts on the line and goes on.
        let redrawn = vec![
            [0.0, 0.0, 600.0, 0.0],
            [0.0, 0.0, 600.0, 0.0],
            [100.0, 0.0, 200.0, 0.0],
            [400.0, 0.0, 1000.0, 0.0],
        ];
        // The second line leaves the tolerance only after the first one has ended.
        let drifting = vec![[0.0, 0.0, 1000.0, 0.0], [900.0, 0.0, 1500.0, 0.003]];
        let steep = redrawn.iter().map(|l| [l[0] * 0.6, l[0] * -0.8, l[2] * 0.6, l[2] * -0.8]);
        for (name, lines, unique_len, unique_count) in [
            ("near_start", near_start, 1000.0, 1),
            ("gap", gap, 999.9991, 1),
            // Neighbours are within the tolerance, every second line is not.
            ("chain", chain, 3000.0, 3),
            ("steep", steep.collect(), 1000.0, 1),
            ("redrawn", redrawn, 1000.0, 1),
            ("drifting", drifting, 1500.0, 2),
        ] {
            let expected = relate(&lines);
            assert!((metric(&expected, "unique_len") - unique_len).abs() < 1e-6, "{name}: {expected}");
            assert_eq!(expected["unique_count"], json!(unique_count), "{name}: {expected}");
            for (turn, mut drawn) in orders(&lines).into_iter().enumerate() {
                for (i, line) in drawn.iter_mut().enumerate() {
                    if (turn >> i) & 1 == 1 {
                        *line = reversed(*line);
                    }
                }
                let got = relate(&drawn);
                for key in ["unique_len", "unique_count"] {
                    assert_eq!(got[key], expected[key], "{name}, {key}: {drawn:?}");
                }
                assert!(metric(&got, "unique_len") <= metric(&got, "main_len") + 1e-9, "{name}");
            }
        }
    }

    #[test]
    fn lines_that_only_cross_or_run_apart_are_all_kept() {
        let crossing = relate(&[[0.0, -5.0, 1000.0, 5.0], [0.0, 5.0, 1000.0, -5.0]]);
        assert_eq!(metric(&crossing, "collinear_dup_len"), 0.0, "{crossing}");
        assert_eq!(crossing["unique_count"], json!(2));
        let apart = relate(&[[0.0, 0.0, 500.0, 0.0], [500.002, 0.0, 900.0, 0.0]]);
        assert_eq!(metric(&apart, "collinear_dup_len"), 0.0, "{apart}");
        assert_eq!(apart["unique_count"], json!(2));
    }

    #[test]
    fn separates_collinear_dups_caps_parallel_pairs_and_cross_layer_overlap() {
        let target_flat = vec![
            // Double-line band along y=0 and y=200 (len=4000), plus exact duplicate of top face
            mock_flat(1, "BAND", [0.0, 0.0], [4000.0, 0.0]),
            mock_flat(2, "BAND", [0.0, 200.0], [4000.0, 200.0]),
            mock_flat(3, "BAND", [0.0, 200.0], [4000.0, 200.0]),
            // Two short end caps <= 250
            mock_flat(4, "BAND", [0.0, 0.0], [0.0, 200.0]),
            mock_flat(5, "BAND", [4000.0, 0.0], [4000.0, 200.0]),
            // Single unpaired line (len=1500)
            mock_flat(6, "BAND", [0.0, 1000.0], [1500.0, 1000.0]),
        ];
        // Reference layer matching 2500 of the double-line band at y=-10
        let against_flat = vec![mock_flat(7, "REF", [0.0, -10.0], [2500.0, -10.0])];
        let cfg = RelationsCfg {
            target_layers: HashSet::from(["band".to_owned()]),
            against_layers: HashSet::from(["ref".to_owned()]),
            bbox: None,
            parallel_gap: Some([40.0, 350.0]),
            max_cap_len: 250.0,
            collinear_tol: 1e-2,
            cos_tol: 2.0_f64.to_radians().cos(),
            against_max_gap: 250.0,
            same_layer_only: false,
        };
        let mut by_layer = BTreeMap::new();
        let main = collect_seg_vecs(&target_flat, cfg.bbox, cfg.max_cap_len, Some(&mut by_layer));
        let against = collect_seg_vecs(&against_flat, cfg.bbox, cfg.max_cap_len, None);
        let res = summarize_relations_output(&main, &against, &cfg, by_layer);
        assert!((res["raw_len"].as_f64().unwrap() - 13_900.0).abs() < 1e-6);
        assert!((res["short_cap_len"].as_f64().unwrap() - 400.0).abs() < 1e-6);
        assert!((res["collinear_dup_len"].as_f64().unwrap() - 4_000.0).abs() < 1e-6);
        assert!((res["unique_len"].as_f64().unwrap() - 9_500.0).abs() < 1e-6);
        assert!((res["paired_face_len"].as_f64().unwrap() - 8_000.0).abs() < 1e-6);
        assert!((res["paired_centerline_approx_len"].as_f64().unwrap() - 4_000.0).abs() < 1e-6);
        assert!((res["unpaired_len"].as_f64().unwrap() - 1_500.0).abs() < 1e-6);
        // REF covers [0..2500] on both faces (y=0 gap=10, y=200 gap=210) -> 5000 on BAND faces
        assert!((res["against_matched_len"].as_f64().unwrap() - 5_000.0).abs() < 1e-6);
    }

    fn seg(a: [f64; 2], b: [f64; 2]) -> SegVec {
        make_seg_vec(&mock_flat(0, "L", a, b), None).expect("non-degenerate test segment")
    }

    /// Length of `u` matched by `v` within `gap`, with the default 2 degree angle tolerance.
    fn band_len(u: &SegVec, v: &SegVec, gap: [f64; 2]) -> f64 {
        let cos_tol = 2.0_f64.to_radians().cos();
        sum_intervals(interval_overlap_with_band(u, v, gap[0], gap[1], cos_tol))
    }

    /// `against_matched_len` of MAIN (0,0)-(1000,0) against one REF line within `max_gap`.
    fn against_matched(reference: [f64; 4], max_gap: f64) -> f64 {
        let target_flat = vec![mock_flat(1, "MAIN", [0.0, 0.0], [1000.0, 0.0])];
        let against_flat = vec![mock_flat(
            2,
            "REF",
            [reference[0], reference[1]],
            [reference[2], reference[3]],
        )];
        let cfg = RelationsCfg {
            target_layers: HashSet::from(["main".to_owned()]),
            against_layers: HashSet::from(["ref".to_owned()]),
            bbox: None,
            parallel_gap: None,
            max_cap_len: 0.0,
            collinear_tol: 1e-3,
            cos_tol: 2.0_f64.to_radians().cos(),
            against_max_gap: max_gap,
            same_layer_only: false,
        };
        let mut by_layer = BTreeMap::new();
        let main = collect_seg_vecs(&target_flat, None, 0.0, Some(&mut by_layer));
        let against = collect_seg_vecs(&against_flat, None, 0.0, None);
        let res = summarize_relations_output(&main, &against, &cfg, by_layer);
        res["against_matched_len"].as_f64().expect("against_matched_len")
    }

    fn assert_close(got: f64, want: f64, label: &str) {
        assert!((got - want).abs() < 1e-6, "{label}: got {got}, want {want}");
    }

    #[test]
    fn against_match_uses_distance_inside_overlap_not_whole_partner_average() {
        // #875: partner extended far beyond the overlap stays within 1..11 over x in [0, 1000].
        assert_close(against_matched([0.0, 1.0, 1000.0, 11.0], 20.0), 1000.0, "same span");
        assert_close(against_matched([0.0, 1.0, 10000.0, 101.0], 20.0), 1000.0, "extended");
        // Distance falls from 35 to exactly 20 over the overlap: only an endpoint touches the band.
        assert_close(against_matched([0.0, 35.0, 2000.0, 5.0], 20.0), 0.0, "endpoint touch");
        assert_close(against_matched([0.0, 5.0, 1000.0, 5.0], 20.0), 1000.0, "parallel");
        // Reversed drawing direction of the reference must not change the result.
        assert_close(against_matched([10000.0, 101.0, 0.0, 1.0], 20.0), 1000.0, "reversed");
        assert_close(against_matched([2000.0, 5.0, 0.0, 35.0], 20.0), 0.0, "reversed touch");
        // Partner extending past both ends of MAIN only credits MAIN's own length.
        assert_close(against_matched([-5000.0, 3.0, 6000.0, 3.0], 20.0), 1000.0, "covering");
    }

    #[test]
    fn band_match_counts_partial_reverse_zero_crossing_and_min_gap() {
        let u = seg([0.0, 0.0], [1000.0, 0.0]);
        let u_rev = seg([1000.0, 0.0], [0.0, 0.0]);
        // Partial: offset rises 0 -> 30, within 20 for x in [0, 666.67].
        let rising = seg([0.0, 0.0], [1000.0, 30.0]);
        let rising_rev = seg([1000.0, 30.0], [0.0, 0.0]);
        assert_close(band_len(&u, &rising, [0.0, 20.0]), 2000.0 / 3.0, "partial");
        assert_close(band_len(&u_rev, &rising_rev, [0.0, 20.0]), 2000.0 / 3.0, "partial rev");
        // Crossing zero distance: offset -15 -> 15.
        let cross = seg([0.0, -15.0], [1000.0, 15.0]);
        let cross_rev = seg([1000.0, 15.0], [0.0, -15.0]);
        assert_close(band_len(&u, &cross, [0.0, 10.0]), 2000.0 / 3.0, "cross zero");
        // Non-zero min gap splits the crossing into [166.67, 333.33] and [666.67, 833.33].
        assert_close(band_len(&u, &cross, [5.0, 10.0]), 1000.0 / 3.0, "cross min gap");
        assert_close(band_len(&u_rev, &cross_rev, [5.0, 10.0]), 1000.0 / 3.0, "cross min rev");
        let cross_ivs = interval_overlap_with_band(&u, &cross, 5.0, 10.0, 0.99);
        assert_eq!(cross_ivs.len(), 2, "{cross_ivs:?}");
        // Non-zero min gap on exact parallels, on both sides of `u`.
        let parallel = |y: f64| seg([0.0, y], [1000.0, y]);
        assert_close(band_len(&u, &parallel(5.0), [10.0, 20.0]), 0.0, "too close");
        assert_close(band_len(&u, &parallel(15.0), [10.0, 20.0]), 1000.0, "above");
        assert_close(band_len(&u, &parallel(-15.0), [10.0, 20.0]), 1000.0, "below");
        // Controls: too far, no along-axis overlap, and beyond the angle tolerance.
        assert_close(band_len(&u, &parallel(25.0), [0.0, 20.0]), 0.0, "too far");
        let disjoint = seg([2000.0, 5.0], [3000.0, 5.0]);
        let angled = seg([0.0, 0.0], [1000.0, 60.0]);
        assert_close(band_len(&u, &disjoint, [0.0, 20.0]), 0.0, "disjoint");
        assert_close(band_len(&u, &angled, [0.0, 20.0]), 0.0, "angled");
    }
}
