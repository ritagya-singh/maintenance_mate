#!/usr/bin/env bash
# End-to-end verification of this package on a pristine clone.
# Usage: bash verification/run_verification.sh /tmp/verify
#
# The evaluation and the live service run against the pinned sample corpus in
# backend/eval/fixtures/manuals, so these logs reproduce whatever real manuals the
# clone happens to carry in backend/data/manuals.
set -uo pipefail
DEST="${1:-/tmp/verify}"
PKG="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
rm -rf "$DEST" && mkdir -p "$DEST"
git clone -q --depth 1 https://github.com/ritagya-singh/maintenance_mate "$DEST/maintenance_mate"
cd "$DEST/maintenance_mate"
bash "$PKG/apply.sh" . > "$PKG/verification/00-apply.log" 2>&1
cd backend
python3 -m pip install -q -r requirements.txt -r requirements-dev.txt -r requirements-eval.txt > "$PKG/verification/01-install.log" 2>&1
echo "install exit: $?" >> "$PKG/verification/01-install.log"
python3 -m pytest -q > "$PKG/verification/02-pytest.log" 2>&1; echo "pytest exit: $?" >> "$PKG/verification/02-pytest.log"
python3 eval/test_metrics.py > "$PKG/verification/03-test-metrics.log" 2>&1; echo "exit: $?" >> "$PKG/verification/03-test-metrics.log"
python3 eval/make_label_set.py --check eval/labels.csv --docs data/manuals > "$PKG/verification/04-label-check.log" 2>&1; echo "exit: $?" >> "$PKG/verification/04-label-check.log"
python3 eval/run_eval.py --docs eval/fixtures/manuals --labels eval/labels.csv > "$PKG/verification/05-run-eval.log" 2>&1; echo "exit: $?" >> "$PKG/verification/05-run-eval.log"
python3 eval/answer_eval.py --docs eval/fixtures/manuals --labels eval/labels.csv > "$PKG/verification/06-answer-eval.log" 2>&1; echo "exit: $?" >> "$PKG/verification/06-answer-eval.log"
python3 eval/error_analysis.py --per-question per_question.csv --labels eval/labels.csv --docs eval/fixtures/manuals > "$PKG/verification/07-error-analysis.log" 2>&1; echo "exit: $?" >> "$PKG/verification/07-error-analysis.log"
python3 eval/pdf_parity.py --manual eval/fixtures/manuals/MAN-CMP-01.md > "$PKG/verification/08-pdf-parity.log" 2>&1; echo "exit: $?" >> "$PKG/verification/08-pdf-parity.log"
MANUALS_DIR=eval/fixtures/manuals python3 eval.py eval_questions.example.csv > "$PKG/verification/09-eval-py.log" 2>&1; echo "exit: $?" >> "$PKG/verification/09-eval-py.log"
python3 -c "from app import config; print(config.describe())" > "$PKG/verification/10-config.log" 2>&1
MIN_SCORE_BM25=4.5 python3 -c "from app import config; print('override threshold:', config.min_score('bm25'))" >> "$PKG/verification/10-config.log" 2>&1
MANUALS_DIR=/tmp/does-not-exist python3 -m uvicorn app.main:app --port 8099 > "$PKG/verification/11-missing-manuals.log" 2>&1
echo "exit: $?" >> "$PKG/verification/11-missing-manuals.log"
# live service
rm -rf logs
MANUALS_DIR=eval/fixtures/manuals python3 -m uvicorn app.main:app --host 127.0.0.1 --port 8098 > "$PKG/verification/12-uvicorn.log" 2>&1 &
UV=$!
sleep 7
{
  echo "== GET /api/health"; curl -s http://127.0.0.1:8098/api/health | python3 -m json.tool
  echo "== GET /api/search?q=compressor will not unload"
  curl -s "http://127.0.0.1:8098/api/search?q=compressor+will+not+unload" | python3 -c "import json,sys;d=json.load(sys.stdin);print(d['decision']);print('threshold',d['threshold']);[print(' ',h['chunk_id'],h['kind'],h['score']) for h in d['hits'][:3]]"
  echo "== GET /api/search?q=chocolate cake (refusal)"
  curl -s "http://127.0.0.1:8098/api/search?q=chocolate+cake+recipe" | python3 -c "import json,sys;d=json.load(sys.stdin);print(d['decision'])"
  echo "== POST /api/ask (answered)"
  curl -s -X POST http://127.0.0.1:8098/api/ask -H 'Content-Type: application/json' -d '{"question":"compressor will not unload when the receiver is full"}' | python3 -c "import json,sys;a=json.load(sys.stdin)['answer'];print({k:a[k] for k in ('status','reason_code','trace_id')});print('causes',len(a['causes']),'checks',len(a['checks']),'safety',len(a['safety']),'sources',len(a['sources']))"
  echo "== POST /api/ask (refused)"
  curl -s -X POST http://127.0.0.1:8098/api/ask -H 'Content-Type: application/json' -d '{"question":"what is the best recipe for chocolate cake"}' | python3 -c "import json,sys;a=json.load(sys.stdin)['answer'];print(a['status'],a['reason_code'],'|',a['reason'])"
  echo "== decision log"
  tail -2 logs/retrieval.jsonl
} > "$PKG/verification/13-live-api.log" 2>&1
kill $UV 2>/dev/null
wait $UV 2>/dev/null
echo "done: $PKG/verification"
