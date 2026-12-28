# The commands of issues 886 and 887 with one binary.
b=$1; w=$(mktemp -d); r=$PWD
f=$r/tests/fixtures/public_dwgs/blocks_and_tables_-_metric.dwg
I=9820c6ec468d4826f6230b1fdf8afc61
L=234a2702b24c0612160a52a0124e7e97
cd $w
for s in $I $L; do MAIYULAO_TRACE_JSONL=two.jsonl $b measure "$f" --source "instance:$s" --json | head -c 160; echo " exit ${PIPESTATUS[0]}"; done
for s in instance:$L instance:$I $L; do echo "replay $s"; $b doctor --replay two.jsonl --source "$s" --json | python3 -c 'import json,sys;d=json.load(sys.stdin);print(d["total"],[(e["outcome"],e["data"]["source"][:4],e["data"]["detail"].get("selector")) for e in d["events"]])'; done
for ids in '"A","B"' '"A","A"'; do $b eval --json --code "for(const id of [$ids]) console.log('x'.repeat(180)+id+'y'.repeat(120)); return 1" | python3 -c 'import json,sys;d=json.load(sys.stdin);print(len(d["logs"]),[l[-30:] for l in d["logs"]],d.get("stats"))'; done
cd $r
