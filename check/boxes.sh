# The commands of issue 889 with one binary, and the boxes of all fixture drawings.
b=$1; w=$(mktemp -d); r=$PWD; cd $w
j() { python3 -c "import json,sys;d=json.load(sys.stdin);print($1)"; }
for s in 'thin:d.ellipse([0,0],100,0.001)' 'circle:d.circle(12.34567,-7.65432,33.33333)'; do
  n=${s%%:*}
  $b eval --workspace . --code "const d=new cad.Drawing({units:'mm'});${s#*:};d.save('$n.dwg');d.close();return true" --json > /dev/null
  box=$($b inspect $n.dwg --json | j '",".join(str(d["inspect"]["bbox"][k]) for k in ("xmin","ymin","xmax","ymax"))')
  echo "$n inspect $box"
  echo "$n pdf $($b render $n.dwg --layout Model -o $n.pdf --json | j 'd["pages"][0]["bbox"]')"
  echo "$n whole $($b measure $n.dwg --json | j '(d["total_linear_length"],d["total_net_area"])')"
  echo "$n in box $($b measure $n.dwg --bbox=$box --json | j '(d["total_linear_length"],d["total_net_area"])')"
done
cd $r
for f in $(find tests/fixtures -name '*.dwg' -o -name '*.dxf' | sort); do
  echo "$f $($b inspect "$f" --json 2>/dev/null | j '[(d["inspect"].get(k) or {}).get(c) for k in ("bbox","extents_bbox") for c in ("xmin","ymin","xmax","ymax","width","height")]' 2>/dev/null)"
done
