"""Two garden plans with 700 trees, shrubs and lamps: all upright, and turned at random."""
import math, random, sys
import ezdxf

def make(path, turned, scaled=False, fine="PLANT-FINE"):
    random.seed(7)
    doc = ezdxf.new("R2013")
    msp = doc.modelspace()
    for n in ("PLANT", "PLANT-FINE", "LAMP", "ROAD"):
        doc.layers.add(n)
    names = []
    for k, (r, rays) in enumerate([(3.0, 36), (2.2, 28), (1.2, 18), (0.5, 6)]):
        b = doc.blocks.new(f"TREE{k}")
        names.append(b.name)
        b.add_circle((0, 0), r, dxfattribs={"layer": "PLANT"})
        for i in range(rays):
            a = 2 * math.pi * i / rays
            q = [(r * f * math.cos(a + d), r * f * math.sin(a + d)) for f, d in ((0.15, 0), (0.5, 0.05), (0.75, -0.04), (0.97, 0.02))]
            b.add_lwpolyline(q, dxfattribs={"layer": fine})
            b.add_arc((r * 0.9 * math.cos(a), r * 0.9 * math.sin(a)), r * 0.12, 0, 200, dxfattribs={"layer": "PLANT"})
    for i in range(700):
        s = random.choice([0.8, 1.0, 1.0, 1.25]) if scaled else 1.0
        msp.add_blockref(random.choice(names), (random.uniform(0, 400), random.uniform(0, 280)),
                         dxfattribs={"rotation": random.uniform(0, 360) if turned else 0, "xscale": s, "yscale": s})
    for i in range(300):
        y = i * 280 / 300
        msp.add_lwpolyline([(x, y + 3 * math.sin(x / 9 + i)) for x in range(0, 400, 8)], dxfattribs={"layer": "ROAD"})
    doc.saveas(path)

make(sys.argv[1] + "/garden_upright.dxf", False)
make(sys.argv[1] + "/garden_turned.dxf", True)
make(sys.argv[1] + "/garden_turned_scaled.dxf", True, True)
make(sys.argv[1] + "/garden_turned_one_layer.dxf", True, True, "PLANT")
