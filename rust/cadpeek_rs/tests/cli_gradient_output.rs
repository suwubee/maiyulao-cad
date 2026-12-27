#![cfg(feature = "cli")]
//! A gradient HATCH keeps all its colors and its shape in PNG, SVG and PDF.
use acadrust::{
    entities::{
        hatch::{BoundaryEdge, BoundaryPath, BoundaryPathFlags, HatchGradientPattern, PolylineEdge},
        Hatch,
    },
    types::{Color, Vector3},
    CadDocument, DxfWriter, EntityType,
};
use std::path::{Path, PathBuf};

#[path = "support/bounded_cli.rs"]
mod bounded_cli;
use bounded_cli::{hermetic_tempdir, path_str, run_json};

const RED: [u8; 3] = [255, 0, 0];
const GREEN: [u8; 3] = [0, 255, 0];
const BLUE: [u8; 3] = [0, 0, 255];

/// A square from (0, 0) to (100, 100) filled with one gradient.
fn drawing(dir: &Path, name: &str, colors: &[(f64, [u8; 3])]) -> PathBuf {
    let corners = [(0.0, 0.0), (100.0, 0.0), (100.0, 100.0), (0.0, 100.0)];
    let mut flags = BoundaryPathFlags::POLYLINE;
    flags.set_external(true);
    let mut boundary = BoundaryPath::with_flags(flags);
    boundary.add_edge(BoundaryEdge::Polyline(PolylineEdge {
        vertices: corners.iter().map(|&(x, y)| Vector3::new(x, y, 0.0)).collect(),
        is_closed: true,
    }));
    let mut gradient = HatchGradientPattern::new();
    gradient.enabled = true;
    gradient.name = name.to_owned();
    for &(at, [r, g, b]) in colors {
        gradient.add_color(at, Color::from_rgb(r, g, b));
    }
    let mut hatch = Hatch::solid();
    hatch.add_path(boundary);
    hatch.gradient_color = gradient;
    let mut doc = CadDocument::new();
    doc.add_entity(EntityType::Hatch(Box::new(hatch))).expect("add hatch");
    let path = dir.join(format!("{name}.dxf"));
    DxfWriter::new(&doc).write_to_file(&path).expect("write dxf");
    path
}

fn render(dir: &Path, source: &Path, extension: &str, options: &[&str]) -> PathBuf {
    let out = source.with_extension(extension);
    let mut args = vec!["render", path_str(source), "-o", path_str(&out), "--json"];
    args.extend(options);
    let result = run_json(&args, dir, extension);
    assert_eq!(result["ok"], true, "{result}");
    out
}

/// Colors on the filled part of the picture, at places from 0 to 1 counted from the lower left.
fn colors_at(picture: &Path, places: &[(f64, f64)]) -> Vec<[u8; 3]> {
    let picture = image::open(picture).expect("open picture").to_rgb8();
    let (mut low, mut high) = ((u32::MAX, u32::MAX), (0, 0));
    for (x, y, pixel) in picture.enumerate_pixels() {
        if pixel.0 != [255; 3] {
            low = (low.0.min(x), low.1.min(y));
            high = (high.0.max(x), high.1.max(y));
        }
    }
    let on = |from: u32, to: u32, part: f64| {
        (f64::from(from) + f64::from(to - from) * part.clamp(0.01, 0.99)).round() as u32
    };
    places
        .iter()
        .map(|&(x, y)| picture.get_pixel(on(low.0, high.0, x), on(low.1, high.1, 1.0 - y)).0)
        .collect()
}

fn assert_colors(picture: &Path, expected: &[((f64, f64), [u8; 3])]) {
    let places: Vec<(f64, f64)> = expected.iter().map(|e| e.0).collect();
    for (got, (place, want)) in colors_at(picture, &places).into_iter().zip(expected) {
        let near = got.iter().zip(want).all(|(a, b)| a.abs_diff(*b) <= 16);
        assert!(near, "{got:?} is not {want:?} at {place:?} in {}", picture.display());
    }
}

#[test]
fn every_color_of_a_linear_gradient_is_drawn() {
    let dir = hermetic_tempdir();
    let source = drawing(dir.path(), "LINEAR", &[(0.0, RED), (0.5, GREEN), (1.0, BLUE)]);
    let expected = [((0.0, 0.5), RED), ((0.5, 0.5), GREEN), ((1.0, 0.5), BLUE), ((0.5, 1.0), GREEN)];
    for renderer in ["tiny-skia", "vello"] {
        let picture = render(dir.path(), &source, "png", &["--renderer", renderer]);
        assert_colors(&picture, &expected);
    }

    let svg = std::fs::read_to_string(render(dir.path(), &source, "svg", &[])).expect("read svg");
    let (_, gradient) = svg.split_once("<linearGradient ").expect("a linear gradient");
    let (gradient, rest) = gradient.split_once("</linearGradient>").expect("end of the gradient");
    let stops: Vec<&str> = gradient.split("stop-color=\"").skip(1).map(|s| &s[..7]).collect();
    assert_eq!(stops, ["#ff0000", "#00ff00", "#0000ff"]);
    let id = gradient.split('"').nth(1).expect("id of the gradient");
    assert!(rest.contains(&format!("fill=\"url(#{id})\"")), "the fill must use {id}");

    let pdf = std::fs::read(render(dir.path(), &source, "pdf", &[])).expect("read pdf");
    assert!(contains(&pdf, b"/ShadingType 2"));
}

#[test]
fn a_part_of_the_drawing_shows_its_part_of_the_gradient() {
    let dir = hermetic_tempdir();
    let source = drawing(dir.path(), "LINEAR", &[(0.0, RED), (0.5, GREEN), (1.0, BLUE)]);
    let picture = render(dir.path(), &source, "png", &["--bbox=0,0,50,50"]);
    let picture = image::open(picture).expect("open picture").to_rgb8();
    let blue = picture.pixels().filter(|p| p.0[2] > 60 && p.0[0] < 60 && p.0[1] < 195).count();
    assert_eq!(blue, 0, "the blue end lies outside of this part");
}

#[test]
fn a_cylinder_and_a_sphere_have_the_last_color_in_the_middle() {
    let dir = hermetic_tempdir();
    let two = [(0.0, RED), (1.0, BLUE)];
    let cylinder = drawing(dir.path(), "CYLINDER", &two);
    let picture = render(dir.path(), &cylinder, "png", &[]);
    assert_colors(&picture, &[((0.0, 0.5), RED), ((0.5, 0.0), BLUE), ((0.5, 1.0), BLUE), ((1.0, 0.5), RED)]);

    let sphere = drawing(dir.path(), "SPHERICAL", &two);
    for renderer in ["tiny-skia", "vello"] {
        let picture = render(dir.path(), &sphere, "png", &["--renderer", renderer]);
        assert_colors(&picture, &[((0.0, 0.0), RED), ((0.5, 0.5), BLUE), ((1.0, 1.0), RED)]);
    }
    let svg = std::fs::read_to_string(render(dir.path(), &sphere, "svg", &[])).expect("read svg");
    assert!(svg.contains("<radialGradient "));
    let pdf = std::fs::read(render(dir.path(), &sphere, "pdf", &[])).expect("read pdf");
    assert!(contains(&pdf, b"/ShadingType 3"));

    let inverted = drawing(dir.path(), "INVSPHERICAL", &two);
    let picture = render(dir.path(), &inverted, "png", &[]);
    assert_colors(&picture, &[((0.0, 0.0), BLUE), ((0.5, 0.5), RED), ((1.0, 1.0), BLUE)]);
}

fn contains(bytes: &[u8], part: &[u8]) -> bool {
    bytes.windows(part.len()).any(|w| w == part)
}
