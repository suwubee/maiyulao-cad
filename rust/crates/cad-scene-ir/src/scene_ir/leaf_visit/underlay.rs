//! Bounds of PDF, DWF and DGN underlays.
use super::*;
use acadrust::entities::{Underlay, UnderlayDisplayFlags};
use acadrust::types::{Vector2, Vector3};

const EXTENT_UNKNOWN: &str = "underlay_extent_unknown";

/// Separate the regions without an area and the number of underlays without a stored extent from
/// the reasons that shorten wire lengths. A missing extent concerns only bounds.
pub(in crate::scene_ir) fn split_reasons(
    mut errors: BTreeMap<&'static str, usize>,
) -> (region_area::OmittedRegions, usize, Vec<String>) {
    let unknown_extents = errors.remove(EXTENT_UNKNOWN).unwrap_or_default();
    let (regions, lengths) = region_area::OmittedRegions::split_off(errors);
    (regions, unknown_extents, lengths)
}

pub(in crate::scene_ir) fn unknown_extents_reason(count: usize) -> Option<String> {
    (count > 0).then(|| format!("{EXTENT_UNKNOWN}({count})"))
}

/// The clip boundary in the coordinates of the owner. Without an active one the whole page is
/// shown, and the drawing does not store its size.
fn clip_outline(underlay: &Underlay) -> Option<Vec<Vector3>> {
    if !underlay.flags.contains(UnderlayDisplayFlags::CLIPPING) {
        return None;
    }
    match *underlay.clip_boundary_vertices.as_slice() {
        [] | [_] => None,
        // Opposite corners of a rectangle along the axes of the page.
        [a, b] => {
            let mut rectangle = underlay.clone();
            rectangle.clip_boundary_vertices =
                vec![a, Vector2::new(b.x, a.y), b, Vector2::new(a.x, b.y)];
            Some(rectangle.world_clip_boundary())
        }
        _ => Some(underlay.world_clip_boundary()),
    }
}

impl BuildCtx<'_> {
    /// One row per underlay: its clip boundary, or the insertion point alone.
    pub(super) fn visit_underlay(
        &mut self,
        underlay: &Underlay,
        leaf: LeafVisitCtx<'_>,
    ) -> Option<[f64; 4]> {
        let outline = clip_outline(underlay).unwrap_or_else(|| {
            *self.projection_errors.entry(EXTENT_UNKNOWN).or_default() += 1;
            vec![underlay.insertion_point]
        });
        let points: Vec<[f64; 2]> = outline
            .into_iter()
            .map(|p| leaf.world.apply_xyz_xy(p.x, p.y, p.z).into())
            .collect();
        let bbox = bbox_from_points(&points)?;
        self.push_entity(
            SceneEntity {
                representation: Representation::BoundingBox,
                handle: leaf.handle,
                handle_hex: leaf.handle_hex,
                etype: leaf.etype,
                layer: leaf.layer,
                space: leaf.space.to_string(),
                block_path: Arc::clone(leaf.block_path),
                bbox,
                points,
                ..Default::default()
            },
            leaf.clips,
        );
        Some(bbox)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use acadrust::entities::{Insert, Line, UnderlayType};

    fn underlay(x: f64, y: f64) -> Underlay {
        Underlay::at_point(UnderlayType::Pdf, Vector3::new(x, y, 0.0))
    }

    fn scene(doc: &CadDocument) -> NormalizedScene {
        build_normalized_scene_with_opts(doc, None, "Model", false, &[]).unwrap()
    }

    fn boxes(scene: &NormalizedScene) -> Vec<[f64; 4]> {
        scene.entities.iter().filter(|e| e.etype == "UNDERLAY").map(|e| e.bbox).collect()
    }

    fn assert_box(got: [f64; 4], want: [f64; 4]) {
        assert!(got.iter().zip(&want).all(|(a, b)| (a - b).abs() < 1e-9), "{got:?} != {want:?}");
    }

    #[test]
    fn underlay_without_a_clip_boundary_reports_its_unknown_extent() {
        // The origin is where a page is attached by default.
        for (x, y) in [(0.0, 0.0), (16.0, 15.0)] {
            let mut doc = CadDocument::new();
            doc.add_entity(EntityType::Underlay(underlay(x, y))).unwrap();
            let scene = scene(&doc);
            assert_eq!(boxes(&scene), [[x, y, x, y]]);
            assert_eq!(scene.degraded_reasons(), ["underlay_extent_unknown(1)"]);
            assert!(scene.quantity_degradations().is_empty());
        }
    }

    #[test]
    fn stored_vertices_bound_the_underlay_only_while_clipping_is_on() {
        let mut page = underlay(10.0, 20.0);
        page.set_rectangular_clip(Vector2::new(1.0, 0.0), Vector2::new(3.0, 1.0));
        page.set_scale(2.0);
        page.rotation = std::f64::consts::FRAC_PI_4;
        let corners = page.clip_boundary_vertices.clone();
        for (vertices, clipping) in [(corners.clone(), true), (vec![corners[0], corners[2]], true), (corners, false)] {
            page.clip_boundary_vertices = vertices;
            page.flags.set(UnderlayDisplayFlags::CLIPPING, clipping);
            let mut doc = CadDocument::new();
            doc.add_entity(EntityType::Underlay(page.clone())).unwrap();
            let scene = scene(&doc);
            let [bbox] = boxes(&scene)[..] else { panic!("one underlay row") };
            if clipping {
                // Corners 2,0 6,0 6,2 2,2 turned by 45 degrees.
                let s = std::f64::consts::SQRT_2;
                assert_box(bbox, [10.0, 20.0 + s, 10.0 + 3.0 * s, 20.0 + 4.0 * s]);
                assert!(scene.degraded_reasons().is_empty(), "{:?}", scene.degraded_reasons());
            } else {
                assert_eq!(bbox, [10.0, 20.0, 10.0, 20.0]);
                assert_eq!(scene.degraded_reasons(), ["underlay_extent_unknown(1)"]);
            }
        }
    }

    #[test]
    fn every_placed_underlay_counts() {
        let mut doc = CadDocument::new();
        let mut record = acadrust::tables::BlockRecord::new("SHEET");
        record.handle = doc.allocate_handle();
        let owner = record.handle;
        doc.block_records.add(record).unwrap();
        let mut page = EntityType::Underlay(underlay(1.0, 2.0));
        page.common_mut().owner_handle = owner;
        doc.add_entity(page).unwrap();
        for x in [100.0, 200.0] {
            let mut insert = Insert::new("SHEET", Vector3::new(x, 0.0, 0.0));
            insert.set_x_scale(3.0);
            doc.add_entity(EntityType::Insert(insert)).unwrap();
        }
        doc.add_entity(EntityType::Line(Line::from_coords(0.0, 0.0, 0.0, 5.0, 0.0, 0.0))).unwrap();
        let scene = scene(&doc);
        assert_eq!(boxes(&scene), [[103.0, 2.0, 103.0, 2.0], [203.0, 2.0, 203.0, 2.0]]);
        assert_eq!(scene.placement_reasons(), ["underlay_extent_unknown(2)"]);
    }
}
