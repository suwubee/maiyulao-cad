//! Shape and colors of a gradient HATCH, shared by the PNG, PDF and SVG output.

use acadrust::entities::HatchGradientPattern;
use acadrust::types::Color;

use super::ResolvedColor;

/// A linear gradient runs from `start` to `end`. A radial one has its center at `start` and
/// reaches its last color at the distance of `end`. Both points are world coordinates, so a
/// cropped picture or a tile shows its own part of the same gradient.
#[derive(Debug, Clone)]
pub struct GradientFillMeta {
    pub radial: bool,
    pub start: [f64; 2],
    pub end: [f64; 2],
    /// Position from 0 to 1 and color, in rising order.
    pub stops: Vec<(f32, ResolvedColor)>,
}

impl GradientFillMeta {
    /// `None` when there are fewer than two colors or the area has no extent.
    pub(super) fn of_hatch(
        gradient: &HatchGradientPattern,
        loops: &[Vec<[f64; 2]>],
        to_world: impl Fn(f64, f64) -> (f64, f64),
        color_of: impl Fn(Color) -> ResolvedColor,
    ) -> Option<Self> {
        if gradient.colors.len() < 2 {
            return None;
        }
        let stops = gradient.colors.iter().map(|c| (c.value as f32, color_of(c.color))).collect();
        let (sin, cos) = gradient.angle.sin_cos();
        let origin = to_world(0.0, 0.0);
        let direction = |x: f64, y: f64| {
            let p = to_world(x, y);
            [p.0 - origin.0, p.1 - origin.1]
        };
        let frame = Frame::around(loops, direction(cos, sin), direction(-sin, cos))?;
        Some(Self::new(&gradient.name, &frame, in_order(stops)))
    }

    /// The names come from the CAD format. The last color is the highlight: it lies in the middle
    /// of a cylinder or a sphere and at the foot of a hemisphere. `INV` swaps the colors.
    fn new(name: &str, frame: &Frame, mut stops: Vec<(f32, ResolvedColor)>) -> Self {
        let name = name.trim().to_ascii_uppercase();
        let shape = match name.strip_prefix("INV") {
            Some(shape) => {
                stops = reversed(&stops);
                shape
            }
            None => name.as_str(),
        };
        let (left, right) = (-1.0, 1.0);
        match shape {
            "SPHERICAL" => Self {
                radial: true,
                start: frame.point(0.0, 0.0),
                end: frame.point(right, 1.0),
                stops: reversed(&stops),
            },
            "HEMISPHERICAL" => Self {
                radial: true,
                start: frame.point(0.0, -1.0),
                end: frame.point(right, 1.0),
                stops: reversed(&stops),
            },
            _ => Self {
                radial: false,
                start: frame.point(left, 0.0),
                end: frame.point(right, 0.0),
                stops: if shape == "CYLINDER" { there_and_back(&stops) } else { stops },
            },
        }
    }
}

/// Smallest box around the filled area whose sides follow the angle of the gradient.
struct Frame {
    along: [f64; 2],
    up: [f64; 2],
    middle: [f64; 2],
    half: [f64; 2],
}

impl Frame {
    fn around(loops: &[Vec<[f64; 2]>], along: [f64; 2], up: [f64; 2]) -> Option<Self> {
        let length = along[0].hypot(along[1]);
        if !length.is_finite() || length <= 0.0 {
            return None;
        }
        let along = [along[0] / length, along[1] / length];
        // A mirrored block turns the upper side of its gradient over.
        let side = if along[0] * up[1] < along[1] * up[0] { -1.0 } else { 1.0 };
        let up = [-along[1] * side, along[0] * side];
        let mut low = [f64::INFINITY; 2];
        let mut high = [f64::NEG_INFINITY; 2];
        for p in loops.iter().flatten() {
            for (k, axis) in [along, up].iter().enumerate() {
                let place = p[0] * axis[0] + p[1] * axis[1];
                low[k] = low[k].min(place);
                high[k] = high[k].max(place);
            }
        }
        let half = [(high[0] - low[0]) * 0.5, (high[1] - low[1]) * 0.5];
        if !half.iter().all(|h| h.is_finite() && *h > 0.0) {
            return None;
        }
        let middle = [low[0] + half[0], low[1] + half[1]];
        Some(Self { along, up, middle, half })
    }

    /// World point for a place in the box, from -1 to 1 on both axes.
    fn point(&self, x: f64, y: f64) -> [f64; 2] {
        let u = self.middle[0] + x * self.half[0];
        let v = self.middle[1] + y * self.half[1];
        [u * self.along[0] + v * self.up[0], u * self.along[1] + v * self.up[1]]
    }
}

/// Colors in rising order. Colors without usable positions are spread evenly.
fn in_order(mut stops: Vec<(f32, ResolvedColor)>) -> Vec<(f32, ResolvedColor)> {
    for stop in &mut stops {
        stop.0 = stop.0.clamp(0.0, 1.0);
    }
    let usable = stops.iter().all(|s| s.0.is_finite()) && stops.iter().any(|s| s.0 != stops[0].0);
    if !usable {
        let last = stops.len().saturating_sub(1).max(1) as f32;
        for (i, stop) in stops.iter_mut().enumerate() {
            stop.0 = i as f32 / last;
        }
    }
    stops.sort_by(|a, b| a.0.total_cmp(&b.0));
    stops
}

fn reversed(stops: &[(f32, ResolvedColor)]) -> Vec<(f32, ResolvedColor)> {
    stops.iter().rev().map(|&(at, color)| (1.0 - at, color)).collect()
}

fn there_and_back(stops: &[(f32, ResolvedColor)]) -> Vec<(f32, ResolvedColor)> {
    let there = stops.iter().map(|&(at, color)| (at * 0.5, color));
    let back = stops.iter().rev().map(|&(at, color)| (1.0 - at * 0.5, color));
    there.chain(back).collect()
}

#[cfg(test)]
mod tests {
    use super::*;

    const RED: u8 = 1;
    const GREEN: u8 = 3;
    const BLUE: u8 = 5;

    fn hatch_gradient(name: &str, degrees: f64, colors: &[(f64, u8)]) -> HatchGradientPattern {
        let mut gradient = HatchGradientPattern::new();
        gradient.enabled = true;
        gradient.name = name.to_owned();
        gradient.angle = degrees.to_radians();
        for &(at, index) in colors {
            gradient.add_color(at, Color::Index(index));
        }
        gradient
    }

    fn index_color(color: Color) -> ResolvedColor {
        match color {
            Color::Index(index) => ResolvedColor::Aci(index),
            other => panic!("unexpected color {other:?}"),
        }
    }

    /// A gradient on the rectangle from (0, 0) to (40, 20).
    fn filled(name: &str, degrees: f64, colors: &[(f64, u8)]) -> GradientFillMeta {
        let area = vec![vec![[0.0, 0.0], [40.0, 0.0], [40.0, 20.0], [0.0, 20.0]]];
        GradientFillMeta::of_hatch(&hatch_gradient(name, degrees, colors), &area, |x, y| (x, y), index_color)
            .expect("two colors on a real area")
    }

    fn colors(gradient: &GradientFillMeta) -> Vec<(f32, u8)> {
        let index = |color| match color {
            ResolvedColor::Aci(index) => index,
            other => panic!("unexpected color {other:?}"),
        };
        gradient.stops.iter().map(|&(at, color)| (at, index(color))).collect()
    }

    fn assert_near(got: [f64; 2], want: [f64; 2]) {
        assert!((got[0] - want[0]).hypot(got[1] - want[1]) < 1e-9, "{got:?} is not {want:?}");
    }

    #[test]
    fn a_linear_gradient_keeps_every_color_and_reaches_both_sides() {
        let g = filled("LINEAR", 0.0, &[(0.0, RED), (0.25, GREEN), (1.0, BLUE)]);
        assert!(!g.radial);
        assert_near(g.start, [0.0, 10.0]);
        assert_near(g.end, [40.0, 10.0]);
        assert_eq!(colors(&g), [(0.0, RED), (0.25, GREEN), (1.0, BLUE)]);
        let up = filled("LINEAR", 90.0, &[(0.0, RED), (1.0, BLUE)]);
        assert_near(up.start, [20.0, 0.0]);
        assert_near(up.end, [20.0, 20.0]);
    }

    #[test]
    fn the_last_color_is_in_the_middle_of_a_cylinder_and_a_sphere() {
        let two = [(0.0, RED), (1.0, BLUE)];
        let cylinder = filled("CYLINDER", 0.0, &two);
        assert!(!cylinder.radial);
        assert_eq!(colors(&cylinder), [(0.0, RED), (0.5, BLUE), (0.5, BLUE), (1.0, RED)]);
        assert_eq!(colors(&filled("INVCYLINDER", 0.0, &two)), [(0.0, BLUE), (0.5, RED), (0.5, RED), (1.0, BLUE)]);
        let sphere = filled("SPHERICAL", 0.0, &two);
        assert!(sphere.radial);
        assert_near(sphere.start, [20.0, 10.0]);
        assert_near(sphere.end, [40.0, 20.0]);
        assert_eq!(colors(&sphere), [(0.0, BLUE), (1.0, RED)]);
        assert_eq!(colors(&filled("invspherical", 0.0, &two)), two.map(|(at, c)| (at as f32, c)));
    }

    #[test]
    fn a_hemisphere_stands_on_the_lower_side_of_its_own_axes() {
        let two = [(0.0, RED), (1.0, BLUE)];
        assert_near(filled("HEMISPHERICAL", 0.0, &two).start, [20.0, 0.0]);
        assert_near(filled("HEMISPHERICAL", 90.0, &two).start, [40.0, 10.0]);
        // In a block mirrored on the x axis the lower side is above.
        let area = vec![vec![[0.0, 0.0], [40.0, 0.0], [40.0, 20.0], [0.0, 20.0]]];
        let gradient = hatch_gradient("HEMISPHERICAL", 0.0, &two);
        let mirrored = GradientFillMeta::of_hatch(&gradient, &area, |x, y| (x, -y), index_color).unwrap();
        assert_near(mirrored.start, [20.0, 20.0]);
    }

    #[test]
    fn colors_without_usable_positions_are_spread_evenly() {
        for at in [0.0, f64::NAN] {
            let g = filled("LINEAR", 0.0, &[(at, RED), (at, GREEN), (at, BLUE)]);
            assert_eq!(colors(&g), [(0.0, RED), (0.5, GREEN), (1.0, BLUE)]);
        }
        assert_eq!(colors(&filled("LINEAR", 0.0, &[(1.0, RED), (0.0, BLUE)])), [(0.0, BLUE), (1.0, RED)]);
    }

    #[test]
    fn one_color_or_an_empty_area_has_no_gradient() {
        let area = vec![vec![[0.0, 0.0], [40.0, 0.0], [40.0, 20.0]]];
        let flat = vec![vec![[0.0, 0.0], [40.0, 0.0], [20.0, 0.0]]];
        let one = hatch_gradient("LINEAR", 0.0, &[(0.0, RED)]);
        let two = hatch_gradient("LINEAR", 0.0, &[(0.0, RED), (1.0, BLUE)]);
        assert!(GradientFillMeta::of_hatch(&one, &area, |x, y| (x, y), index_color).is_none());
        assert!(GradientFillMeta::of_hatch(&two, &flat, |x, y| (x, y), index_color).is_none());
        assert!(GradientFillMeta::of_hatch(&two, &[], |x, y| (x, y), index_color).is_none());
    }
}
