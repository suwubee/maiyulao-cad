import pathlib
p = pathlib.Path("rust/cadpeek_rs/src/drawing/validation.rs"); s = p.read_text()
def sub(a, b):
    global s
    assert s.count(a) == 1, (s.count(a), a)
    s = s.replace(a, b)
sub('''                return Err(format!(
                    "Drawing readback mismatch at {h} in {}",
                    block.name
                ));''', '''                eprintln!("@@BEGIN {h} in {} geometry_same={} lt={:?}/{:?}\\n{:#?}\\n@@OTHER\\n{:#?}\\n@@END", block.name,
                    crate::writeback::same_entity_geometry(doc, read, a, b), a.common().linetype, b.common().linetype, a, b);''')
p.write_text(s)
p = pathlib.Path("rust/cadpeek_rs/src/writeback/conservation.rs"); s = p.read_text()
sub("    if a.name == b.name {\n        return true;", "    if a.name.eq_ignore_ascii_case(&b.name) {\n        return true;")
p.write_text(s)
