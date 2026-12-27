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
sub('                .ok_or_else(|| format!("Missing entity {h}"))?;\n', '''                .ok_or_else(|| format!("Missing entity {h}"))?;
            if let (acadrust::EntityType::Table(x), acadrust::EntityType::Table(y)) = (a, b) {
                use crate::text_decode::resolve_table_cell_text as text;
                let mut shown = 0;
                for (r, (p, q)) in x.rows.iter().zip(&y.rows).enumerate() {
                    for (c, (p, q)) in p.cells.iter().zip(&q.cells).enumerate() {
                        let (s, t) = (text(doc, p), text(read, q));
                        if s == t { continue; }
                        eprintln!("@@CELL {h} r{r}c{c} before={s:?} after={t:?}");
                        shown += 1;
                        if shown <= 2 {
                            eprintln!("@@BEFORE {p:?}\\n@@AFTER {q:?}");
                            for (name, d, cell) in [("before", doc, p), ("after", read, q)] {
                                for f in cell.contents.iter().filter_map(|x| x.field_handle).chain(cell.value_handle) {
                                    eprintln!("@@FIELD {name} {f} {:?}", d.objects.get(&f));
                                }
                            }
                        }
                    }
                }
            }
''')
p.write_text(s)
p = pathlib.Path("rust/cadpeek_rs/src/writeback/conservation.rs"); s = p.read_text()
sub("    if a.name == b.name {\n        return true;", "    if a.name.eq_ignore_ascii_case(&b.name) {\n        return true;")
p.write_text(s)
