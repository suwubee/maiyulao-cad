//! Where an attached PDF, DWF or DGN page lies in the drawing that attaches it.
use acadrust::entities::{Underlay, UnderlayDisplayFlags, UnderlayType};
use acadrust::objects::{ObjectType, UnderlayDefinition};
use acadrust::types::{Handle, Vector2, Vector3};
use acadrust::{CadDocument, EntityType};
use cad_kernel::transform::Mat4;
use std::borrow::Cow;
use std::collections::{BTreeMap, HashMap};
use std::path::{Path, PathBuf};
use std::sync::OnceLock;

/// Width and height in inches of some pages of a PDF file, by number from 1. `None` stands for a
/// page that cannot be read.
pub type PageSizeHook = fn(&Path, &[usize]) -> Vec<Option<[f64; 2]>>;
static PAGE_SIZE_HOOK: OnceLock<PageSizeHook> = OnceLock::new();

/// Register the PDF reader of the process.
pub fn register_page_size_hook(hook: PageSizeHook) {
    let _ = PAGE_SIZE_HOOK.set(hook);
}

pub fn definition<'a>(doc: &'a CadDocument, underlay: &Underlay) -> Option<&'a UnderlayDefinition> {
    match doc.objects.get(&underlay.definition_handle)? {
        ObjectType::UnderlayDefinition(definition) => Some(definition),
        _ => None,
    }
}

/// The page of the file that a definition names, from 1.
pub fn page_number(definition: &UnderlayDefinition) -> usize {
    definition.page_name.trim().parse().unwrap_or(1).max(1)
}

/// Sizes of the PDF pages that one drawing attaches. The drawing does not store them, so they are
/// read from the files.
#[derive(Debug, Clone, Default, PartialEq)]
pub struct PageSizes {
    /// The drawing. Its folder is where the files are looked up.
    drawing: PathBuf,
    /// What each file gave, by the path that the drawing stores and the number of the page.
    files: BTreeMap<String, BTreeMap<usize, Option<[f64; 2]>>>,
    by_definition: HashMap<Handle, [f64; 2]>,
}

impl PageSizes {
    /// Read the pages that no clip boundary limits. The others have known bounds without the file.
    pub fn read(doc: &CadDocument, drawing: &Path) -> Self {
        let mut sizes = Self { drawing: drawing.to_owned(), ..Default::default() };
        if !doc.objects.values().any(|o| matches!(o, ObjectType::UnderlayDefinition(_))) {
            return sizes;
        }
        let mut pages: HashMap<Handle, (&str, usize)> = HashMap::new();
        for entity in doc.entities() {
            let EntityType::Underlay(underlay) = entity else { continue };
            if underlay.underlay_type != UnderlayType::Pdf || clip_outline(underlay).is_some() {
                continue;
            }
            if let Some(definition) = definition(doc, underlay) {
                let page = (definition.file_path.as_str(), page_number(definition));
                pages.insert(underlay.definition_handle, page);
            }
        }
        for &(file, page) in pages.values() {
            sizes.files.entry(file.to_owned()).or_default().insert(page, None);
        }
        for (file, pages) in &mut sizes.files {
            *pages = measure(&sizes.drawing, file, pages);
        }
        for (handle, (file, page)) in pages {
            if let Some(size) = sizes.files.get(file).and_then(|pages| *pages.get(&page)?) {
                sizes.by_definition.insert(handle, size);
            }
        }
        sizes
    }

    /// True if the drawing attaches no page whose size matters.
    pub fn is_empty(&self) -> bool {
        self.files.is_empty()
    }

    /// Whether the files still give the same sizes. A file can change, or turn up later, without
    /// a change of the drawing.
    pub fn is_current(&self) -> bool {
        self.files.iter().all(|(file, pages)| measure(&self.drawing, file, pages) == *pages)
    }

    pub fn estimated_bytes(&self) -> usize {
        let files = self.files.iter().map(|(file, pages)| file.capacity() + pages.len() * 32 + 64);
        self.drawing.as_os_str().len() + self.by_definition.capacity() * 32 + files.sum::<usize>()
    }
}

/// Sizes of the pages named by the keys of `pages`.
fn measure<T>(
    drawing: &Path,
    file: &str,
    pages: &BTreeMap<usize, T>,
) -> BTreeMap<usize, Option<[f64; 2]>> {
    let numbers: Vec<usize> = pages.keys().copied().collect();
    let sizes = if cad_kernel::request_ctx::request_cancelled() {
        Vec::new()
    } else {
        crate::ensure_domain_hooks_bootstrapped();
        crate::fidelity_ext::resolve_external_underlay_path(file, drawing)
            .zip(PAGE_SIZE_HOOK.get())
            .map(|(path, hook)| hook(&path, &numbers))
            .unwrap_or_default()
    };
    numbers.into_iter().zip(sizes.into_iter().chain(std::iter::repeat(None))).collect()
}

/// From the page, one unit per inch with the origin in its lower left corner, to the coordinates
/// of the owner.
pub fn page_to_owner(underlay: &Underlay) -> Mat4 {
    let at = underlay.insertion_point;
    Mat4::translation(at.x, at.y, at.z)
        .mul(&Mat4::from_ocs_arbitrary_axis(underlay.normal))
        .mul(&Mat4::rotation_z(underlay.rotation))
        .mul(&Mat4::scale(underlay.x_scale, underlay.y_scale, underlay.z_scale))
}

/// The whole page of `size` inches, in the coordinates of the owner.
pub fn page_outline(underlay: &Underlay, [width, height]: [f64; 2]) -> Vec<Vector3> {
    let place = page_to_owner(underlay);
    [(0.0, 0.0), (width, 0.0), (width, height), (0.0, height)]
        .map(|(x, y)| place.transform_point(Vector3::new(x, y, 0.0)))
        .to_vec()
}

/// An inverted clip shows the page outside its boundary, out to the edges of the page.
pub fn clip_is_inverted(underlay: &Underlay) -> bool {
    underlay.clip_inverted || underlay.flags.contains(UnderlayDisplayFlags::CLIP_INSIDE)
}

/// The same points multiplied by one power of two that brings the largest magnitude near one.
/// Multiplying by a power of two is exact, so the orientation of the result is the orientation
/// of the stored points at any scale, and products of tiny coordinates no longer underflow.
fn unit_scaled(points: &[Vector2]) -> Option<Vec<[f64; 2]>> {
    if !points.iter().all(|p| p.x.is_finite() && p.y.is_finite()) {
        return None;
    }
    let largest = points.iter().flat_map(|p| [p.x.abs(), p.y.abs()]).fold(0.0, f64::max);
    if largest == 0.0 {
        return None;
    }
    // Two factors, so neither leaves the finite range for any exponent of a finite double.
    let exponent = largest.log2().floor() as i32;
    let (first, second) = (2f64.powi(-exponent / 2), 2f64.powi(exponent / 2 - exponent));
    Some(points.iter().map(|p| [p.x * first * second, p.y * first * second]).collect())
}

/// True when the vertices enclose an area: finite, and not all on one line.
fn spans_area(vertices: &[Vector2]) -> bool {
    let Some(points) = unit_scaled(vertices) else { return false };
    let first = points[0];
    let Some(&second) = points.iter().find(|&&p| p != first) else { return false };
    points.iter().any(|&p| cad_kernel::orient2d(first, second, p) != 0.0)
}

/// True when the placement maps an area of the page to an area of the owner.
fn placement_is_regular(underlay: &Underlay) -> bool {
    [underlay.x_scale, underlay.y_scale].iter().all(|s| s.is_finite() && *s != 0.0)
        && underlay.rotation.is_finite()
}

/// The active clip boundary in the coordinates of the owner, inverted or not. `None` for one
/// that does not enclose an area, which clips nothing.
pub fn clip_boundary(underlay: &Underlay) -> Option<Vec<Vector3>> {
    if !underlay.flags.contains(UnderlayDisplayFlags::CLIPPING) {
        return None;
    }
    let vertices: Cow<[Vector2]> = match underlay.clip_boundary_vertices.as_slice() {
        [] | [_] => return None,
        // Opposite corners of a rectangle along the axes of the page.
        &[a, b] => Cow::Owned(vec![a, Vector2::new(b.x, a.y), b, Vector2::new(a.x, b.y)]),
        all => Cow::Borrowed(all),
    };
    if !spans_area(&vertices) || !placement_is_regular(underlay) {
        return None;
    }
    Some(match vertices {
        Cow::Borrowed(_) => underlay.world_clip_boundary(),
        Cow::Owned(rectangle) => {
            let mut page = underlay.clone();
            page.clip_boundary_vertices = rectangle;
            page.world_clip_boundary()
        }
    })
}

/// The clip boundary where it is the edge of what is shown. Otherwise the visible part of the
/// page reaches the edges of the page, and the drawing does not store its size.
pub fn clip_outline(underlay: &Underlay) -> Option<Vec<Vector3>> {
    clip_boundary(underlay).filter(|_| !clip_is_inverted(underlay))
}

/// The edge of what is shown, in the coordinates of the owner. `None` if it is the edge of a page
/// of unknown size.
pub fn outline(underlay: &Underlay, sizes: &PageSizes) -> Option<Vec<Vector3>> {
    clip_outline(underlay).or_else(|| {
        let size = *sizes.by_definition.get(&underlay.definition_handle)?;
        placement_is_regular(underlay).then(|| page_outline(underlay, size))
    })
}

/// Bounds of [`outline`] after `place`. Without `sizes`, only a clip boundary has known bounds.
pub fn bounds(
    underlay: &Underlay,
    sizes: Option<&PageSizes>,
    place: &Mat4,
) -> Option<(f64, f64, f64, f64)> {
    let edge = sizes.map_or_else(|| clip_outline(underlay), |sizes| outline(underlay, sizes))?;
    let points: Vec<[f64; 2]> =
        edge.iter().map(|p| place.apply_xyz_xy(p.x, p.y, p.z).into()).collect();
    cad_kernel::geom2d::bbox_from_points(&points).map(Into::into)
}
