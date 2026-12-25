//! Write the lines of a repeated block once.
//!
//! A part is a run of shapes from one instance of a block, on one layer and with one clip. If a
//! shift, a turn or a mirror takes every point of one part to the points of another, both are the
//! same Form XObject on the page. The blocks can have different names, as the copies of a dynamic
//! block do. Instances with another scale have parts of their own, because a pen has its width on
//! paper. So have instances that reach beyond the page, which are cut there.
//!
//! Text, images, patterns and gradients stay where they are and end a part.
use super::{Layers, PdfEmitter, PdfViewport};
use crate::rich_ir::{RichPrimitive, RichSceneIR};
use krilla::{geom::Transform, graphic::Graphic};
use lopdf::{Document, Object};
use std::collections::{hash_map::DefaultHasher, HashMap};
use std::hash::{Hash, Hasher};
use std::ops::Range;

/// Largest distance in pt between a point of a part and the same point of its form.
const TOLERANCE_PT: f64 = 0.001;
/// Viewers need longer for many tiny forms than for the lines in them.
const MIN_POINTS: usize = 32;
/// A form costs an object in the file, so it has to save at least this many points.
const MIN_SAVED_POINTS: usize = 128;
const MIN_USES: usize = 3;
/// Forms with the same kinds of shapes, for example one for each scale.
const MAX_VARIANTS: usize = 64;
/// Room around a form in pt. Viewers draw a line at least one pixel wide, which is 3 pt at 25 %.
const ROOM_PT: f32 = 4.0;

struct Part {
    /// Kind, pen and number of points of every shape, as a hash.
    key: u64,
    shapes: Range<usize>,
}

struct Form {
    shapes: Range<usize>,
    points: Vec<(f64, f64)>,
    /// The point with the largest distance from the first one.
    far: usize,
    uses: usize,
    drawn: Option<(Graphic, usize)>,
}

#[derive(Clone, Copy)]
struct Placed {
    end: usize,
    form: usize,
    motion: Motion,
}

/// The parts of a page that are drawn with a form, by their first shape.
#[derive(Default)]
pub(super) struct BlockParts {
    placed: HashMap<usize, Placed>,
    forms: Vec<Form>,
}

impl BlockParts {
    pub(super) fn find(ir: &RichSceneIR, vp: &PdfViewport) -> Self {
        let mut found = Self::default();
        // People measure in a plot to scale, so it keeps the exact points of every instance.
        if vp.to_scale {
            return found;
        }
        let parts = parts(ir);
        let mut instances: HashMap<u64, usize> = HashMap::new();
        for part in &parts {
            *instances.entry(part.key).or_default() += 1;
        }
        let mut variants: HashMap<u64, Vec<usize>> = HashMap::new();
        for Part { key, shapes } in parts {
            if instances.get(&key).is_none_or(|&n| n < MIN_USES) {
                continue;
            }
            let Some(points) = page_points(&ir.primitives[shapes.clone()], vp) else {
                continue;
            };
            let known = variants.entry(key).or_default();
            let same = known.iter().find_map(|&form| {
                let motion = found.forms[form].motion_to(&points)?;
                let source = &ir.primitives[found.forms[form].shapes.clone()];
                let shapes = &ir.primitives[shapes.clone()];
                let same = source.len() == shapes.len()
                    && source.iter().zip(shapes).all(|(a, b)| alike(a, b, vp.scale));
                same.then_some((form, motion))
            });
            let start = shapes.start;
            let end = shapes.end;
            let (form, motion) = match same {
                Some(same) => same,
                None if known.len() < MAX_VARIANTS => {
                    known.push(found.forms.len());
                    found.forms.push(Form::new(shapes, points));
                    (found.forms.len() - 1, Motion::NONE)
                }
                None => continue,
            };
            found.forms[form].uses += 1;
            found.placed.insert(start, Placed { end, form, motion });
        }
        let forms = &found.forms;
        found.placed.retain(|_, placed| forms[placed.form].is_worth_it());
        found.forms.iter_mut().for_each(|form| form.points = Vec::new());
        found
    }
}

impl Form {
    fn new(shapes: Range<usize>, points: Vec<(f64, f64)>) -> Self {
        let from_first = |p: &(f64, f64)| (p.0 - points[0].0).hypot(p.1 - points[0].1);
        let far = (0..points.len())
            .max_by(|&a, &b| from_first(&points[a]).total_cmp(&from_first(&points[b])))
            .unwrap_or(0);
        Self { shapes, points, far, uses: 0, drawn: None }
    }

    fn is_worth_it(&self) -> bool {
        self.uses >= MIN_USES && (self.uses - 1) * self.points.len() >= MIN_SAVED_POINTS
    }

    /// How to move this form onto the points of a part, if that is possible.
    fn motion_to(&self, points: &[(f64, f64)]) -> Option<Motion> {
        if points.len() != self.points.len() {
            return None;
        }
        let from = [self.points[0], self.points[self.far]];
        let to = [points[0], points[self.far]];
        let shift = Motion { e: to[0].0 - from[0].0, f: to[0].1 - from[0].1, ..Motion::NONE };
        [Some(shift), Motion::turn(from, to, false), Motion::turn(from, to, true)]
            .into_iter()
            .flatten()
            .find(|motion| motion.takes(&self.points, points))
    }
}

/// `x' = a x + c y + e`, `y' = b x + d y + f` in page points, without a scale.
#[derive(Debug, Clone, Copy)]
struct Motion {
    a: f64,
    b: f64,
    c: f64,
    d: f64,
    e: f64,
    f: f64,
}

impl Motion {
    const NONE: Self = Self { a: 1.0, b: 0.0, c: 0.0, d: 1.0, e: 0.0, f: 0.0 };

    /// The turn that takes the first two points to the others, after a mirror if asked for.
    fn turn(from: [(f64, f64); 2], to: [(f64, f64); 2], mirror: bool) -> Option<Self> {
        let side = if mirror { -1.0 } else { 1.0 };
        let (px, py) = (from[1].0 - from[0].0, (from[1].1 - from[0].1) * side);
        let (qx, qy) = (to[1].0 - to[0].0, to[1].1 - to[0].1);
        let (p, q) = (px.hypot(py), qx.hypot(qy));
        if p < TOLERANCE_PT || (p - q).abs() > TOLERANCE_PT {
            return None;
        }
        let cos = (px * qx + py * qy) / (p * q);
        let sin = (px * qy - py * qx) / (p * q);
        let (a, b, c, d) = (cos, sin, -sin * side, cos * side);
        let e = to[0].0 - (a * from[0].0 + c * from[0].1);
        let f = to[0].1 - (b * from[0].0 + d * from[0].1);
        Some(Self { a, b, c, d, e, f })
    }

    fn takes(&self, from: &[(f64, f64)], to: &[(f64, f64)]) -> bool {
        from.iter().zip(to).all(|(p, q)| {
            let x = self.a * p.0 + self.c * p.1 + self.e;
            let y = self.b * p.0 + self.d * p.1 + self.f;
            (x - q.0).hypot(y - q.1) <= TOLERANCE_PT
        })
    }

    fn transform(&self) -> Transform {
        let [a, b, c, d, e, f] = [self.a, self.b, self.c, self.d, self.e, self.f].map(|v| v as f32);
        Transform::from_row(a, b, c, d, e, f)
    }
}

/// krilla makes the bounds of a form as tight as its lines. Without some room, viewers cut the
/// outermost thin lines, because these are wider on the screen than on paper.
pub(super) fn leave_room(pdf: &mut Document) {
    for object in pdf.objects.values_mut() {
        let Ok(form) = object.as_stream_mut() else { continue };
        let is_form = form.dict.get(b"Subtype").and_then(Object::as_name).is_ok_and(|name| name == b"Form");
        if !is_form || form.dict.has(b"Group") {
            continue;
        }
        let Ok(bounds) = form.dict.get_mut(b"BBox").and_then(Object::as_array_mut) else { continue };
        for (side, room) in bounds.iter_mut().zip([-ROOM_PT, -ROOM_PT, ROOM_PT, ROOM_PT]) {
            if let Ok(at) = side.as_float() {
                *side = Object::from(at + room);
            }
        }
    }
}

/// Split the instances of all blocks into parts that have enough points.
fn parts(ir: &RichSceneIR) -> Vec<Part> {
    let mut parts = Vec::new();
    let mut open: Option<OpenPart> = None;
    for (range, instance) in ir.block_ranges() {
        for index in range {
            let Some(shape) = ir.primitives.get(index) else { break };
            let points = point_count(shape);
            let joins = open.as_ref().is_some_and(|part| {
                part.instance == instance
                    && part.shapes.end == index
                    && ir.primitives.get(part.shapes.start).is_some_and(|first| goes_with(ir, first, shape))
            });
            if points == 0 || !joins {
                parts.extend(open.take().and_then(OpenPart::close));
            }
            if points > 0 {
                open.get_or_insert_with(|| OpenPart::new(instance, index)).add(shape, points);
            }
        }
    }
    parts.extend(open.and_then(OpenPart::close));
    parts
}

struct OpenPart {
    instance: usize,
    shapes: Range<usize>,
    points: usize,
    kinds: DefaultHasher,
}

impl OpenPart {
    fn new(instance: usize, first: usize) -> Self {
        Self { instance, shapes: first..first, points: 0, kinds: DefaultHasher::new() }
    }

    fn add(&mut self, shape: &RichPrimitive, points: usize) {
        (std::mem::discriminant(shape), shape.style_id(), points).hash(&mut self.kinds);
        self.shapes.end += 1;
        self.points += points;
    }

    fn close(self) -> Option<Part> {
        (self.points >= MIN_POINTS).then(|| Part { key: self.kinds.finish(), shapes: self.shapes })
    }
}

/// Same layer and same clip, so one mark and one clip path are enough for both.
fn goes_with(ir: &RichSceneIR, a: &RichPrimitive, b: &RichPrimitive) -> bool {
    let layer = |shape: &RichPrimitive| ir.styles.get(shape.style_id()).map(|s| &s.layer_name);
    a.clip_id() == b.clip_id() && (a.style_id() == b.style_id() || layer(a) == layer(b))
}

/// Points of a shape that can be in a part, 0 for every other one.
fn point_count(shape: &RichPrimitive) -> usize {
    match shape {
        RichPrimitive::StrokePolyline { pts, .. } => pts.len(),
        // Four curves.
        RichPrimitive::Circle { .. } => 4,
        RichPrimitive::StrokeSegments(s) if s.hatch_clip_loops.is_none() && s.hatch_tiling.is_none() => {
            s.segments.len() * 2
        }
        RichPrimitive::FilledContours { contours, gradient: None, .. } => contours.iter().map(Vec::len).sum(),
        RichPrimitive::WipeoutMask { polygon, .. } => polygon.len(),
        _ => 0,
    }
}

/// The points of all shapes on the page, or nothing if one of them is outside of the drawn area.
fn page_points(shapes: &[RichPrimitive], vp: &PdfViewport) -> Option<Vec<(f64, f64)>> {
    let [x0, y0, x1, y1] = vp.clip_rect();
    let mut points = Vec::new();
    let mut inside = true;
    let mut add = |p: &[f64; 2], radius: f64| {
        let (x, y) = vp.world_to_pt_f64(p[0], p[1]);
        inside &= x - radius >= x0 && x + radius <= x1 && y - radius >= y0 && y + radius <= y1;
        points.push((x, y));
    };
    for shape in shapes {
        match shape {
            RichPrimitive::StrokePolyline { pts, .. } => pts.iter().for_each(|p| add(p, 0.0)),
            RichPrimitive::Circle { center, radius, .. } => add(center, radius.abs() * vp.scale),
            RichPrimitive::StrokeSegments(s) => s.segments.iter().for_each(|(a, b)| {
                add(a, 0.0);
                add(b, 0.0);
            }),
            RichPrimitive::FilledContours { contours, .. } => {
                contours.iter().flatten().for_each(|p| add(p, 0.0));
            }
            RichPrimitive::WipeoutMask { polygon, .. } => polygon.iter().for_each(|p| add(p, 0.0)),
            _ => return None,
        }
    }
    (inside && !points.is_empty()).then_some(points)
}

/// Same pen and same kind of shape, so that only the place can differ.
fn alike(a: &RichPrimitive, b: &RichPrimitive, scale: f64) -> bool {
    use RichPrimitive::{Circle, FilledContours, StrokePolyline, StrokeSegments, WipeoutMask};
    let near = |a: f64, b: f64| ((a - b) * scale).abs() <= TOLERANCE_PT;
    if a.style_id() != b.style_id() {
        return false;
    }
    match (a, b) {
        (
            StrokePolyline { pts, closed, width_mul, constant_width_world, force_solid, explicit_dash_px, .. },
            StrokePolyline { pts: q, closed: c, width_mul: w, constant_width_world: k, force_solid: f, explicit_dash_px: d, .. },
        ) => {
            (pts.len(), closed, width_mul, force_solid, explicit_dash_px) == (q.len(), c, w, f, d)
                && near(*constant_width_world, *k)
        }
        (Circle { radius, width_mul, force_solid, .. }, Circle { radius: r, width_mul: w, force_solid: f, .. }) => {
            (width_mul, force_solid) == (w, f) && near(radius.abs(), r.abs())
        }
        (StrokeSegments(a), StrokeSegments(b)) => {
            (a.segments.len(), a.width_mul, a.force_solid) == (b.segments.len(), b.width_mul, b.force_solid)
        }
        (
            FilledContours { contours, fill_rule, use_fill_palette, alpha_override, .. },
            FilledContours { contours: q, fill_rule: r, use_fill_palette: u, alpha_override: o, .. },
        ) => {
            (fill_rule, use_fill_palette, alpha_override) == (r, u, o)
                && contours.iter().map(Vec::len).eq(q.iter().map(Vec::len))
        }
        (WipeoutMask { polygon, .. }, WipeoutMask { polygon: q, .. }) => polygon.len() == q.len(),
        _ => false,
    }
}

impl PdfEmitter<'_, '_> {
    /// Draw the part that begins with this shape, if it has a form. Returns the shape after it.
    pub(super) fn draw_block_part(&mut self, first: usize) -> Option<usize> {
        let Placed { end, form, motion } = *self.parts.placed.get(&first)?;
        let (ir, shapes) = (self.ir, self.parts.forms[form].shapes.clone());
        let shape = ir.primitives.get(first)?;
        let style = ir.styles.get(shape.style_id())?;
        let (graphic, drawn) = match &self.parts.forms[form].drawn {
            Some(drawn) => drawn.clone(),
            None => {
                let drawn = self.draw_form(shapes);
                self.parts.forms[form].drawn = Some(drawn.clone());
                drawn
            }
        };
        if drawn > 0 {
            if self.layers.enabled() {
                self.switch_ocg_layer(&style.layer_name);
            }
            let clips = self.push_clip_chain(shape.clip_id());
            self.surface.push_transform(&motion.transform());
            self.surface.draw_graphic(graphic);
            self.surface.pop();
            self.pop_clips(clips);
            self.drawn += drawn;
        }
        Some(end)
    }

    /// The shapes where they are on the page, without layer and clip, and how many were drawn.
    fn draw_form(&mut self, shapes: Range<usize>) -> (Graphic, usize) {
        let mut builder = self.surface.stream_builder();
        let drawn = {
            let mut surface = builder.surface();
            let mut form = PdfEmitter {
                pens: None,
                ir: self.ir,
                lut: self.lut,
                vp: self.vp,
                surface: &mut surface,
                font: None,
                font_metrics: None,
                base_lw: self.base_lw,
                clip_paths: Vec::new(),
                graphic_freq: HashMap::new(),
                graphic_cache: HashMap::new(),
                parts: BlockParts::default(),
                drawn: 0,
                text_drawn: 0,
                layers: &mut Layers::default(),
                current_ocg: None,
            };
            form.emit_all(shapes);
            let drawn = form.drawn;
            surface.finish();
            drawn
        };
        (Graphic::new(builder.finish(), false), drawn)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use acadrust::entities::{Insert, LwPolyline, LwVertex};
    use acadrust::types::Vector3;
    use acadrust::{tables::BlockRecord, CadDocument, DxfWriter, EntityType, Layer};
    use lopdf::{content::Content, Dictionary};
    use std::path::Path;

    const LAYERS: [&str; 2] = ["WALL", "FINE"];
    const SHEET: (f64, f64, f64, f64) = (0.0, 0.0, 400.0, 280.0);
    const UNMOVED: [f64; 6] = [1.0, 0.0, 0.0, 1.0, 0.0, 0.0];

    /// A line that no turn or mirror maps to itself.
    fn zigzag(points: usize, layer: &str) -> LwPolyline {
        let mut line = LwPolyline::new();
        line.vertices = (0..points)
            .map(|i| LwVertex::from_coords(i as f64 * 0.7, (i * i % 7) as f64 + i as f64 * 0.1))
            .collect();
        line.common.layer = layer.to_string();
        line
    }

    /// Every block has the same lines, one for each layer.
    fn drawing(points: usize, layers: &[&str], places: &[Insert]) -> CadDocument {
        let mut doc = CadDocument::new();
        for layer in layers {
            doc.layers.add(Layer::new(*layer)).unwrap();
        }
        let names: std::collections::BTreeSet<_> = places.iter().map(|p| p.block_name.as_str()).collect();
        for name in names {
            let mut block = BlockRecord::new(name);
            block.handle = doc.allocate_handle();
            block.block_entity_handle = doc.allocate_handle();
            block.block_end_handle = doc.allocate_handle();
            let owner = block.handle;
            doc.block_records.add(block).unwrap();
            for layer in layers {
                let mut line = zigzag(points, layer);
                line.common.owner_handle = owner;
                doc.add_entity(EntityType::LwPolyline(line)).unwrap();
            }
        }
        for place in places {
            doc.add_entity(EntityType::Insert(place.clone())).unwrap();
        }
        doc
    }

    fn place(x: f64, y: f64) -> Insert {
        Insert::new("CHAIR", Vector3::new(x, y, 0.0))
    }

    /// Strokes in page points, and the layer mark around each form.
    #[derive(Clone)]
    struct Page<'a> {
        pdf: &'a Document,
        strokes: Vec<Vec<[f64; 2]>>,
        forms: Vec<String>,
        mark: String,
    }

    impl Page<'_> {
        fn read(&mut self, data: &[u8], resources: &Dictionary, mut at: [f64; 6]) {
            let (mut saved, mut line) = (Vec::new(), Vec::new());
            for op in Content::decode(data).unwrap().operations {
                let v: Vec<f64> = op.operands.iter().filter_map(|o| o.as_float().ok()).map(f64::from).collect();
                match op.operator.as_str() {
                    "q" => saved.push(at),
                    "Q" => at = saved.pop().unwrap(),
                    "cm" => {
                        let [a, b, c, d, e, f] = at;
                        let turn = |x: f64, y: f64| (a * x + c * y, b * x + d * y);
                        let ((a, b), (c, d), (x, y)) = (turn(v[0], v[1]), turn(v[2], v[3]), turn(v[4], v[5]));
                        at = [a, b, c, d, x + e, y + f];
                    }
                    "m" | "l" => line.push([
                        at[0] * v[0] + at[2] * v[1] + at[4],
                        at[1] * v[0] + at[3] * v[1] + at[5],
                    ]),
                    "S" => self.strokes.push(std::mem::take(&mut line)),
                    "f" => line.clear(),
                    "BDC" => self.mark = String::from_utf8_lossy(op.operands[1].as_name().unwrap()).into(),
                    "Do" => {
                        self.forms.push(self.mark.clone());
                        let forms = resources.get_deref(b"XObject", self.pdf).unwrap().as_dict().unwrap();
                        let name = op.operands[0].as_name().unwrap();
                        let form = forms.get_deref(name, self.pdf).unwrap().as_stream().unwrap();
                        let inner = form.dict.get_deref(b"Resources", self.pdf).unwrap().as_dict().unwrap();
                        let data = form.get_plain_content().unwrap();
                        let bounds = form.dict.get(b"BBox").unwrap().as_array().unwrap();
                        let bounds: Vec<_> = bounds.iter().map(|v| f64::from(v.as_float().unwrap())).collect();
                        let mut alone = Page { strokes: Vec::new(), forms: Vec::new(), ..self.clone() };
                        alone.read(&data, inner, UNMOVED);
                        for p in alone.strokes.concat() {
                            let room = [p[0] - bounds[0], p[1] - bounds[1], bounds[2] - p[0], bounds[3] - p[1]];
                            assert!(room.iter().all(|&room| room >= f64::from(ROOM_PT)), "{room:?}");
                        }
                        self.read(&data, inner, at);
                    }
                    _ => {}
                }
            }
        }
    }

    /// The strokes of the exported page, and the layer mark of each form on it.
    fn export(doc: &CadDocument) -> (Vec<Vec<[f64; 2]>>, Vec<String>) {
        let dir = tempfile::tempdir().unwrap();
        let (dxf, out) = (dir.path().join("sheet.dxf"), dir.path().join("sheet.pdf"));
        DxfWriter::new(doc).write_to_file(&dxf).unwrap();
        let (src, dst) = (dxf.to_str().unwrap(), out.to_str().unwrap());
        super::super::export_pdf_impl(src, dst, "Model", false, "light", Some(SHEET), None, None, false).unwrap();
        let pdf = Document::load(&out).unwrap();
        let id = pdf.get_pages()[&1];
        let resources = pdf.get_page_resources(id).unwrap().0.unwrap();
        let mut page = Page { pdf: &pdf, strokes: Vec::new(), forms: Vec::new(), mark: String::new() };
        page.read(&pdf.get_page_content(id).unwrap(), resources, UNMOVED);
        (page.strokes, page.forms)
    }

    #[test]
    fn a_turned_or_mirrored_block_uses_the_same_form() {
        let places = [
            place(20.0, 30.0),
            place(150.5, 41.7),
            place(260.0, 60.0).with_rotation(0.7),
            place(90.0, 160.0).with_scale(-1.0, 1.0, 1.0),
            place(200.0, 180.0).with_scale(1.0, -1.0, 1.0).with_rotation(2.1),
            place(300.0, 150.0).with_scale(1.5, 1.5, 1.0),
        ];
        let (strokes, forms) = export(&drawing(40, &LAYERS[..1], &places));
        // The larger one has a form of its own only if there are more of its size.
        assert_eq!((strokes.len(), forms.len()), (6, 5));

        // Each of them alone on the sheet has no form.
        for (place, stroke) in places.iter().zip(&strokes) {
            let (alone, forms) = export(&drawing(40, &LAYERS[..1], std::slice::from_ref(place)));
            assert!(forms.is_empty());
            assert_eq!(alone[0].len(), stroke.len());
            for (p, q) in alone[0].iter().zip(stroke) {
                assert!((p[0] - q[0]).hypot(p[1] - q[1]) < 0.003, "{p:?} {q:?}");
            }
        }
    }

    #[test]
    fn equal_blocks_with_other_names_use_the_same_form() {
        let places = [("CHAIR", 20.0), ("CHAIR_2", 120.0), ("CHAIR_3", 220.0)].map(|(name, x)| {
            let mut place = place(x, 30.0);
            place.block_name = name.to_string();
            place
        });
        let (strokes, forms) = export(&drawing(80, &LAYERS[..1], &places));
        assert_eq!((strokes.len(), forms.len()), (3, 3));
    }

    #[test]
    fn a_form_belongs_to_one_layer() {
        let places = [0.0, 1.0, 2.0].map(|i| place(20.0 + 100.0 * i, 30.0));
        let (strokes, forms) = export(&drawing(80, &LAYERS, &places));
        assert_eq!(strokes.len(), 6);
        assert_eq!(forms.len(), 6);
        assert_ne!(forms[0], forms[1]);
        assert_eq!(forms[..2], forms[2..4]);
        assert_eq!(forms[..2], forms[4..]);
    }

    #[test]
    fn short_parts_and_plots_to_scale_have_no_form() {
        let found = |points: usize, to_scale: bool| {
            let places = [0.0, 1.0, 2.0, 3.0, 4.0].map(|i| place(20.0 + 70.0 * i, 30.0));
            let doc = drawing(points, &LAYERS[..1], &places);
            let ir = crate::rich_ir::build_rich_scene_ir(&doc, Path::new(""), "Model", false, None).unwrap();
            let vp = PdfViewport { to_scale, ..PdfViewport::from_bbox(SHEET, 0.0) };
            BlockParts::find(&ir, &vp).placed.len()
        };
        assert_eq!(found(40, false), 5);
        assert_eq!(found(40, true), 0);
        assert_eq!(found(MIN_POINTS - 1, false), 0);
    }
}
