#!/usr/bin/env bash
# Local acceptance test for the notes-summarizer Executa.
#
# Proves the reverse-RPC sampling path WITHOUT a real LLM:
#   summarize tool  ->  sampling/createMessage  ->  local --mock-sampling fixture
#
# Also proves the offline failure mode: without mock-sampling and without an
# LLM account, the summary call fails instead of being computed locally.
#
# Run from the repo root:
#   bash scripts/test_sampling.sh

set -u

# Make the installed CLI (and uv on Windows user Scripts) reachable.
export PATH="/c/Users/YinghuoMars/AppData/Roaming/Python/Python311/Scripts:$PATH"
# Python heredocs may print UTF-8 chars (e.g. "✗") from CLI output; keep the
# stream UTF-8 on Windows where the console default is cp936/gbk.
export PYTHONIOENCODING=utf-8
CLI="npx anna-app"
PLUGIN="--dir ./executas/notes-summarizer"
OUT="test-artifacts"
mkdir -p "$OUT"

NOTE_ARGS='{"notes":["Buy milk","Call the dentist","Write the assessment"],"max_words":60}'

step() { echo; echo "== $1 =="; }

step "1) describe: MANIFEST (host_capabilities llm.sample + summarize tool)"
$CLI executa dev $PLUGIN --describe --json > "$OUT/01-describe.json"
python - <<'PY'
import json
m = json.load(open("test-artifacts/01-describe.json", encoding="utf-8"))
tools = {t["name"] for t in m.get("tools", [])}
print("name:", m.get("name"))
print("tools:", sorted(tools))
print("host_capabilities:", m.get("host_capabilities"))
assert "summarize" in tools, "summarize tool missing from MANIFEST"
assert "llm.sample" in m.get("host_capabilities", []), "llm.sample missing"
print("describe OK")
PY

step "2) health"
$CLI executa dev $PLUGIN --health --json > "$OUT/02-health.json"
cat "$OUT/02-health.json"

step "3) invoke summarize with --mock-sampling (the acceptance path)"
$CLI executa dev $PLUGIN --mock-sampling fixtures/sampling.jsonl \
  --invoke summarize --args "$NOTE_ARGS" --json > "$OUT/03-summarize-mock.json"
python - <<'PY'
import json
r = json.load(open("test-artifacts/03-summarize-mock.json", encoding="utf-8"))
data = r.get("data", r)
print("success:", r.get("success"))
print("model:", data.get("model"))
print("stopReason:", data.get("stopReason"))
print("summary[:60]:", (data.get("summary") or "")[:60])
assert r.get("success") is True, "invoke did not succeed"
assert data.get("summary"), "no summary returned"
print("mock-sampling summarize OK")
PY

step "4) invoke summarize with NO sampling backend (must fail, not fabricate)"
set +e
$CLI executa dev $PLUGIN --no-sampling \
  --invoke summarize --args "$NOTE_ARGS" --json > "$OUT/04-summarize-offline.json" 2> "$OUT/04-summarize-offline.stderr"
code=$?
set -e
python - <<'PY'
import json, os
path = "test-artifacts/04-summarize-offline.json"
stderr = open("test-artifacts/04-summarize-offline.stderr", encoding="utf-8").read()
if os.path.getsize(path):
    r = json.load(open(path, encoding="utf-8"))
    ok = r.get("success") is not True
    print("invoke success:", r.get("success"))
    print("error:", json.dumps(r.get("error", {})))
else:
    ok = "sampling disabled" in stderr
    print("CLI exited with:", stderr.strip())
assert ok, "expected failure when sampling is disabled"
print("offline failure OK — summary is never computed locally")
PY

echo
echo "All checks passed. Evidence in $OUT/"
