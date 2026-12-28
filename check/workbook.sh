# Save measure workbooks, then compare every saved formula value with a real recalculation.
set -u
BIN=$1; D=$(mktemp -d)
for f in canteen blocks_and_tables_-_metric sample_AC1015 lineweights map-of-uae; do
  "$BIN" measure tests/fixtures/public_dwgs/$f.dwg --xlsx "$D/$f.xlsx" --json > "$D/$f.json" 2> "$D/$f.err" || { echo "$f: measure failed"; head -c 300 "$D/$f.err"; }
done
mkdir "$D/ws" && (cd "$D/ws" && "$BIN" eval --workspace "$PWD" --file /tmp/check/totals.js --json | head -c 300; echo; mv totals.xlsx "$D/")
soffice --headless --invisible --norestore "--accept=socket,host=127.0.0.1,port=2002;urp;" > /dev/null 2>&1 &
/usr/bin/python3 /tmp/check/recalc.py "$D"
