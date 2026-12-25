//! Page points with three decimals. One step is 0.35 µm on paper. The full `f32` precision makes
//! the page content of a drawing with many lines up to a third larger and shows nothing more.
use krilla::geom::PathBuilder;

const STEPS_PER_PT: f64 = 1000.0;

/// How to write the points of one shape.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(super) enum PagePoints {
    Rounded,
    /// Rounding would leave no extent, and krilla does not draw such a path.
    Exact,
}

impl PagePoints {
    /// krilla leaves out a stroke that has neither width nor height.
    pub fn stroke(points: &[(f64, f64)]) -> Self {
        let (flat_x, flat_y) = flat(points);
        Self::exact_if(flat_x && flat_y)
    }

    /// krilla leaves out a filled area without width or without height.
    pub fn fill(points: &[(f64, f64)]) -> Self {
        let (flat_x, flat_y) = flat(points);
        Self::exact_if(flat_x || flat_y)
    }

    fn exact_if(exact: bool) -> Self {
        if exact {
            Self::Exact
        } else {
            Self::Rounded
        }
    }

    fn at(self, (x, y): (f64, f64)) -> (f32, f32) {
        match self {
            Self::Rounded => (round(x), round(y)),
            Self::Exact => (x as f32, y as f32),
        }
    }

    /// Add the points as one open subpath.
    pub fn add(self, path: &mut PathBuilder, points: &[(f64, f64)]) {
        let Some((&first, rest)) = points.split_first() else {
            return;
        };
        let (x, y) = self.at(first);
        path.move_to(x, y);
        for &point in rest {
            let (x, y) = self.at(point);
            path.line_to(x, y);
        }
    }
}

fn round(v: f64) -> f32 {
    ((v * STEPS_PER_PT).round() / STEPS_PER_PT) as f32
}

/// Is the shape narrower, or lower, than one step?
fn flat(points: &[(f64, f64)]) -> (bool, bool) {
    let (mut x0, mut y0) = (f64::INFINITY, f64::INFINITY);
    let (mut x1, mut y1) = (f64::NEG_INFINITY, f64::NEG_INFINITY);
    for &(x, y) in points {
        x0 = x0.min(x);
        y0 = y0.min(y);
        x1 = x1.max(x);
        y1 = y1.max(y);
    }
    let step = 1.0 / STEPS_PER_PT;
    (x1 - x0 < step, y1 - y0 < step)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn points_have_three_decimals() {
        let line = [(239.093_717, 323.258_44), (1141.407_2, -0.000_2)];
        let points = PagePoints::stroke(&line);
        assert_eq!(points.at(line[0]), (239.094, 323.258));
        assert_eq!(points.at(line[1]), (1141.407, 0.0));
    }

    #[test]
    fn a_shape_smaller_than_a_step_keeps_its_points() {
        let dot = [(600.000_1, 400.000_1), (600.000_4, 400.000_3)];
        assert_eq!(PagePoints::stroke(&dot), PagePoints::Exact);
        assert_eq!(PagePoints::fill(&dot), PagePoints::Exact);

        // A line may be flat, a filled strip may not.
        let strip = [(10.0, 5.0), (90.0, 5.0), (90.0, 5.000_4), (10.0, 5.000_4)];
        assert_eq!(PagePoints::stroke(&strip), PagePoints::Rounded);
        assert_eq!(PagePoints::fill(&strip), PagePoints::Exact);
        assert_eq!(PagePoints::fill(&[(0.0, 0.0), (1.0, 0.0), (1.0, 1.0)]), PagePoints::Rounded);
    }
}
