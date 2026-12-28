//! The shape of a PDF clip that is more than one upright rectangle: holes, separate windows,
//! polygons. The rectangle around it is handled by `pdf_guard`.

use std::ops::RangeInclusive;

use hayro_interpret::kurbo::Rect;

use crate::pdf_guard::{clip_polygon_rect, clip_segment_rect};

/// More edges than this take too long for every path of a page.
const MAX_EDGES: usize = 10_000;
const MAX_ROWS: usize = 256;
/// Paper millimetres. A line this close to an edge of the clip lies on it, and stays visible.
const ON_EDGE: f64 = 1e-6;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub(crate) enum Side {
    Inside,
    Outside,
    /// An edge of the clip passes through.
    Crossing,
}

/// Rings filled by the even-odd rule, with their edges sorted into horizontal bands.
pub(crate) struct ClipShape {
    loops: Vec<Vec<[f64; 2]>>,
    edges: Vec<[[f64; 2]; 2]>,
    rows: Vec<Vec<usize>>,
    bottom: f64,
    row_height: f64,
}

/// True for the four corners of a rectangle whose sides follow the page.
pub(crate) fn is_upright_rect(ring: &[[f64; 2]]) -> bool {
    let mut sides = ring.iter().zip(ring.iter().cycle().skip(1));
    ring.len() == 4
        && sides.all(|(a, b)| (a[0] - b[0]).abs() <= 1e-9 || (a[1] - b[1]).abs() <= 1e-9)
}

fn cross(u: [f64; 2], v: [f64; 2]) -> f64 {
    u[0] * v[1] - u[1] * v[0]
}

fn minus(a: [f64; 2], b: [f64; 2]) -> [f64; 2] {
    [a[0] - b[0], a[1] - b[1]]
}

impl ClipShape {
    /// `None` if the clip has too many edges.
    pub(crate) fn new(loops: Vec<Vec<[f64; 2]>>) -> Option<Self> {
        let edges: Vec<[[f64; 2]; 2]> = loops
            .iter()
            .flat_map(|ring| ring.iter().zip(ring.iter().cycle().skip(1)))
            .map(|(a, b)| [*a, *b])
            .collect();
        if edges.len() > MAX_EDGES {
            return None;
        }
        let heights = edges.iter().map(|[a, _]| a[1]);
        let bottom = heights.clone().reduce(f64::min).unwrap_or(0.0);
        let top = heights.reduce(f64::max).unwrap_or(0.0);
        let count = edges.len().clamp(1, MAX_ROWS);
        let mut shape = Self {
            loops,
            edges: Vec::new(),
            rows: vec![Vec::new(); count],
            bottom,
            row_height: (top - bottom) / count as f64,
        };
        for (i, [a, b]) in edges.iter().enumerate() {
            for row in shape.rows_between(a[1], b[1]) {
                shape.rows[row].push(i);
            }
        }
        shape.edges = edges;
        Some(shape)
    }

    pub(crate) fn loops(&self) -> &[Vec<[f64; 2]>] {
        &self.loops
    }

    fn row(&self, y: f64) -> usize {
        if self.row_height <= 0.0 {
            return 0;
        }
        // Heights below the first band become 0.
        (((y - self.bottom) / self.row_height) as usize).min(self.rows.len() - 1)
    }

    fn rows_between(&self, y0: f64, y1: f64) -> RangeInclusive<usize> {
        self.row(y0.min(y1) - ON_EDGE)..=self.row(y0.max(y1) + ON_EDGE)
    }

    /// The edges near these heights. One that spans several bands can come more than once.
    fn edges_between(&self, y0: f64, y1: f64) -> impl Iterator<Item = [[f64; 2]; 2]> + '_ {
        self.rows_between(y0, y1).flat_map(move |row| &self.rows[row]).map(move |&i| self.edges[i])
    }

    fn contains(&self, p: [f64; 2]) -> bool {
        let to_the_right = self.rows[self.row(p[1])].iter().filter(|&&i| {
            let [a, b] = self.edges[i];
            (a[1] > p[1]) != (b[1] > p[1])
                && p[0] < a[0] + (p[1] - a[1]) / (b[1] - a[1]) * (b[0] - a[0])
        });
        if to_the_right.count() % 2 == 1 {
            return true;
        }
        self.edges_between(p[1], p[1]).any(|[a, b]| {
            let (along, to_p) = (minus(b, a), minus(p, a));
            let len = along[0].hypot(along[1]);
            let t = (to_p[0] * along[0] + to_p[1] * along[1]) / len;
            cross(along, to_p).abs() <= ON_EDGE * len && (-ON_EDGE..=len + ON_EDGE).contains(&t)
        })
    }

    /// Where a rectangle lies.
    pub(crate) fn side(&self, r: Rect) -> Side {
        if self.edges_between(r.y0, r.y1).any(|[a, b]| clip_segment_rect(a, b, r).is_some()) {
            return Side::Crossing;
        }
        let middle = r.center();
        if self.contains([middle.x, middle.y]) { Side::Inside } else { Side::Outside }
    }

    /// The parts of a segment, from 0 to 1, and whether each of them is visible.
    fn parts(&self, a: [f64; 2], b: [f64; 2]) -> Vec<(f64, f64, bool)> {
        let along = minus(b, a);
        let len = along[0].hypot(along[1]);
        if len <= 0.0 {
            return Vec::new();
        }
        let mut cuts = vec![1.0];
        for [p, q] in self.edges_between(a[1], b[1]) {
            let (edge, to_p) = (minus(q, p), minus(p, a));
            let turn = cross(along, edge);
            if turn.abs() > 1e-12 * len * edge[0].hypot(edge[1]) {
                if (-1e-9..=1.0 + 1e-9).contains(&(cross(to_p, along) / turn)) {
                    cuts.push(cross(to_p, edge) / turn);
                }
            } else if cross(to_p, along).abs() <= ON_EDGE * len {
                for end in [p, q] {
                    let to_end = minus(end, a);
                    cuts.push((to_end[0] * along[0] + to_end[1] * along[1]) / (len * len));
                }
            }
        }
        cuts.retain(|t| *t > 0.0 && *t <= 1.0);
        cuts.sort_by(f64::total_cmp);
        let mut parts: Vec<(f64, f64, bool)> = Vec::new();
        let mut from = 0.0;
        for to in cuts {
            if (to - from) * len <= ON_EDGE && (to < 1.0 || !parts.is_empty()) {
                // Too short to tell. It joins the next part, or the last one at the end.
                if let Some(last) = parts.last_mut().filter(|_| to >= 1.0) {
                    last.1 = to;
                }
                continue;
            }
            let middle = 0.5 * (from + to);
            let visible = self.contains([a[0] + middle * along[0], a[1] + middle * along[1]]);
            match parts.last_mut().filter(|last| last.2 == visible) {
                Some(last) => last.1 = to,
                None => parts.push((from, to, visible)),
            }
            from = to;
        }
        parts
    }

    /// True if no part of the line is hidden.
    pub(crate) fn holds(&self, pts: &[[f64; 2]], closed: bool) -> bool {
        let closing = pts.last().zip(pts.first()).filter(|_| closed).map(|(a, b)| [*a, *b]);
        pts.windows(2)
            .map(|w| [w[0], w[1]])
            .chain(closing)
            .all(|[a, b]| self.parts(a, b).iter().all(|part| part.2))
    }

    /// The visible runs of an open line, in its own direction.
    pub(crate) fn clip_polyline(&self, pts: &[[f64; 2]]) -> Vec<Vec<[f64; 2]>> {
        let mut runs: Vec<Vec<[f64; 2]>> = Vec::new();
        let mut continues = false;
        for w in pts.windows(2) {
            let (a, b) = (w[0], w[1]);
            let at = |t: f64| {
                if t >= 1.0 { b } else { [a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])] }
            };
            for (from, to, visible) in self.parts(a, b) {
                if visible {
                    match runs.last_mut().filter(|_| continues) {
                        Some(run) => run.push(at(to)),
                        None => runs.push(vec![at(from), at(to)]),
                    }
                }
                continues = visible;
            }
        }
        runs
    }

    /// The visible part of rings that are filled by the even-odd rule.
    pub(crate) fn clip_loops(&self, loops: Vec<Vec<[f64; 2]>>) -> Vec<Vec<[f64; 2]>> {
        let corners = loops.iter().flatten().map(|p| Rect::new(p[0], p[1], p[0], p[1]));
        let Some(bounds) = corners.reduce(|a, b| a.union(b)) else {
            return loops;
        };
        match self.side(bounds) {
            Side::Inside => loops,
            Side::Outside => Vec::new(),
            Side::Crossing => {
                // Only the clip around the area counts. The extra millimetre keeps the new edges
                // of these rings away from it.
                let around = bounds.inflate(1.0, 1.0);
                let near = self.loops.iter().map(|ring| clip_polygon_rect(ring, around)).collect();
                crate::hatch_table::even_odd_intersection(loops, near)
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn rect(x: f64, y: f64, w: f64, h: f64) -> Vec<[f64; 2]> {
        vec![[x, y], [x + w, y], [x + w, y + h], [x, y + h]]
    }

    fn frame() -> ClipShape {
        ClipShape::new(vec![rect(0.0, 0.0, 30.0, 20.0), rect(10.0, 5.0, 10.0, 10.0)]).expect("few edges")
    }

    #[test]
    fn a_line_is_cut_at_the_edges_of_the_clip() {
        let clip = frame();
        let round = |v: f64| (v * 1e6).round() / 1e6;
        let runs = |pts: &[[f64; 2]]| -> Vec<Vec<[f64; 2]>> {
            clip.clip_polyline(pts).iter().map(|run| run.iter().map(|p| p.map(round)).collect()).collect()
        };
        assert_eq!(runs(&[[-5.0, 10.0], [40.0, 10.0]]), [vec![[0.0, 10.0], [10.0, 10.0]], vec![[20.0, 10.0], [30.0, 10.0]]]);
        assert_eq!(runs(&[[40.0, 10.0], [25.0, 10.0], [25.0, 2.0]]), [vec![[30.0, 10.0], [25.0, 10.0], [25.0, 2.0]]]);
        assert_eq!(runs(&[[11.0, 6.0], [19.0, 14.0]]), Vec::<Vec<[f64; 2]>>::new());
        // Along the edges of the clip and through its corners.
        let border = [[0.0, 0.0], [30.0, 0.0], [30.0, 20.0]];
        assert_eq!(runs(&border), [border.to_vec()]);
        assert_eq!(runs(&[[5.0, 5.0], [25.0, 5.0]]), [vec![[5.0, 5.0], [25.0, 5.0]]]);
        assert_eq!(runs(&[[5.0, 10.0], [15.0, 0.0]]), [vec![[5.0, 10.0], [15.0, 0.0]]]);
        // A corner of the line in the hole does not join what is left on both sides.
        assert_eq!(runs(&[[5.0, 10.0], [15.0, 10.0], [15.0, 2.0]]).len(), 2);
        assert!(clip.holds(&[[1.0, 1.0], [29.0, 1.0], [29.0, 19.0], [1.0, 19.0]], true));
        assert!(!clip.holds(&[[9.0, 1.0], [9.0, 10.0], [21.0, 10.0]], false));
        assert!(!clip.holds(&[[9.0, 10.0], [9.0, 1.0], [21.0, 1.0], [21.0, 10.0]], true));
    }

    #[test]
    fn rectangles_and_areas_are_placed_against_the_clip() {
        let clip = frame();
        assert_eq!(clip.side(Rect::new(1.0, 1.0, 9.0, 19.0)), Side::Inside);
        assert_eq!(clip.side(Rect::new(11.0, 6.0, 19.0, 14.0)), Side::Outside);
        assert_eq!(clip.side(Rect::new(50.0, 90.0, 60.0, 99.0)), Side::Outside);
        assert_eq!(clip.side(Rect::new(1.0, 1.0, 29.0, 19.0)), Side::Crossing);
        let area = |loops: &[Vec<[f64; 2]>]| loops.iter().map(|l| cad_kernel::contour_signed_area(l)).sum::<f64>().abs();
        assert_eq!(area(&clip.clip_loops(vec![rect(-9.0, -9.0, 90.0, 90.0)])).round(), 500.0);
        assert_eq!(area(&clip.clip_loops(vec![rect(5.0, 5.0, 10.0, 10.0)])).round(), 50.0);
        assert_eq!(clip.clip_loops(vec![rect(1.0, 1.0, 5.0, 5.0)]), [rect(1.0, 1.0, 5.0, 5.0)]);
        assert!(clip.clip_loops(vec![rect(12.0, 7.0, 5.0, 5.0)]).is_empty());
        let nothing = ClipShape::new(Vec::new()).expect("no edges");
        assert_eq!(nothing.side(Rect::new(0.0, 0.0, 1.0, 1.0)), Side::Outside);
        assert!(ClipShape::new(vec![vec![[0.0, 0.0]; MAX_EDGES + 1]]).is_none());
        assert!(is_upright_rect(&rect(1.0, 2.0, 3.0, 4.0)));
        assert!(!is_upright_rect(&[[0.0, 0.0], [5.0, 1.0], [4.0, 6.0], [-1.0, 5.0]]));
    }
}
