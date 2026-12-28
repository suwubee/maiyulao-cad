//! Where an attached PDF, DWF or DGN page lies in the drawing that attaches it.
use acadrust::entities::{Underlay, UnderlayDisplayFlags};
use acadrust::types::{Vector2, Vector3};
use cad_kernel::transform::Mat4;

/// From the page, one unit per inch with the origin in its lower left corner, to the coordinates
/// of the owner.
pub fn page_to_owner(underlay: &Underlay) -> Mat4 {
    let at = underlay.insertion_point;
    Mat4::translation(at.x, at.y, at.z)
        .mul(&Mat4::from_ocs_arbitrary_axis(underlay.normal))
        .mul(&Mat4::rotation_z(underlay.rotation))
        .mul(&Mat4::scale(underlay.x_scale, underlay.y_scale, underlay.z_scale))
}

/// A rectangle along the axes of the page, in the coordinates of the owner.
fn rectangle(underlay: &Underlay, a: Vector2, b: Vector2) -> Vec<Vector3> {
    let place = page_to_owner(underlay);
    [(a.x, a.y), (b.x, a.y), (b.x, b.y), (a.x, b.y)]
        .map(|(x, y)| place.transform_point(Vector3::new(x, y, 0.0)))
        .to_vec()
}

/// The whole page of `size` inches.
pub fn page_outline(underlay: &Underlay, size: [f64; 2]) -> Vec<Vector3> {
    rectangle(underlay, Vector2::new(0.0, 0.0), Vector2::new(size[0], size[1]))
}

/// The clip boundary while it is active. Without one the whole page is shown, and the drawing does
/// not store its size.
pub fn clip_outline(underlay: &Underlay) -> Option<Vec<Vector3>> {
    if !underlay.flags.contains(UnderlayDisplayFlags::CLIPPING) {
        return None;
    }
    match *underlay.clip_boundary_vertices.as_slice() {
        [] | [_] => None,
        // Opposite corners of a rectangle.
        [a, b] => Some(rectangle(underlay, a, b)),
        _ => Some(underlay.world_clip_boundary()),
    }
}
