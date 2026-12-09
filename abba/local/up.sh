#!/bin/bash
# ABBA on this machine: the all-packs stack (six packs, 76 approved questions), the thinking layer with the new UI, the table/document/image adapters, upload sharing on,
# pack Workspaces loaded, and demo logins with different grants. From anywhere:
#   abba/local/up.sh            start (first run builds images and downloads the embedding model and the museum sample: several minutes)
#   abba/local/up.sh down       stop and wipe the data
#   abba/local/up.sh workflow   rebuild and restart only the Temporal worker and gateway after you change demos/payment-workflow
#   abba/local/up.sh layer      rebuild and restart only the thinking layer (and its UI) after you change addons/thinking-layer or abba/web
# Set OMNIGATE_LLM_API_KEY to your Anthropic key for free-form questions; without it the approved questions still work. LOCAL ONLY.
set -eu
HERE=$(cd "$(dirname "$0")" && pwd); ROOT=$(cd "$HERE/../.." && pwd); cd "$ROOT"
F=(-f docker-compose.yml -f demos/all-packs/docker-compose.packs.yml -f addons/thinking-layer/docker-compose.layer.yml -f addons/table-adapter/docker-compose.table.yml
   -f addons/document-adapter/docker-compose.document.yml -f addons/image-adapter/docker-compose.image.yml -f abba/local/docker-compose.abba-local.yml
   -f demos/it-risk-rca/docker-compose.rca.yml -f demos/it-risk-estate/docker-compose.estate.yml -f demos/it-risk-register/docker-compose.register.yml
   -f demos/cyber-exposure/docker-compose.cyber.yml)
# The IT-risk root-cause case (demos/it-risk-rca), the simulated exposure estate (demos/it-risk-estate), the register vocabulary (demos/it-risk-register) and the cyber breach exposure sample (demos/cyber-exposure): their questions join the all-packs ones in one file for the question seeder.
# The live feed (addons/feed-adapter) reads public news feeds from the internet, so it is OFF unless ABBA_FEED=on: it fills Watch with candidates and Sources with health.
[ "${ABBA_FEED:-off}" = "on" ] && F+=(-f addons/feed-adapter/docker-compose.feed.yml)
# The Daily Threat Advisory lives in the private repo sgoil2019/ThinkingSenseApps. When a checkout is found (ABBA_APPS_DIR, default ../ThinkingSenseApps next to
# this checkout), its data (schemas acme and advisory) and standing questions join the sandbox. Its feed reader reads public feeds from the internet, so it is OFF unless
# ADVISORY_FEEDS=on. Without a checkout nothing changes.
ABBA_APPS_DIR=${ABBA_APPS_DIR:-$(cd "$ROOT/.." && pwd)/ThinkingSenseApps}; ACME_QUESTIONS=""
if [ -f "$ABBA_APPS_DIR/advisory/docker-compose.advisory.yml" ]; then
  export ABBA_APPS_DIR; F+=(-f "$ABBA_APPS_DIR/advisory/docker-compose.advisory.yml"); ACME_QUESTIONS="$ABBA_APPS_DIR/advisory/acme-estate/demo-questions-acme.json"
  [ "${ADVISORY_FEEDS:-off}" = "on" ] && F+=(-f "$ABBA_APPS_DIR/advisory/feeds/docker-compose.feeds.yml")
fi
export ACME_QUESTIONS
# The optional estate event replay (demos/it-risk-estate/docker-compose.estate-replay.yml) is not started here: it changes the third exposure answer on purpose.
mkdir -p abba/local/.runtime
python3 - <<'PY'
import json
a = json.load(open("demos/all-packs/demo-questions-all-packs.json")); b = json.load(open("demos/it-risk-rca/demo-questions-rca.json")) + json.load(open("demos/it-risk-estate/demo-questions-estate.json")) + json.load(open("demos/it-risk-estate/demo-questions-priorities.json")) + json.load(open("demos/it-risk-register/demo-questions-register.json")) + json.load(open("demos/cyber-exposure/demo-questions-cyber.json"))
import os
if os.environ.get("ACME_QUESTIONS"): b += json.load(open(os.environ["ACME_QUESTIONS"]))
json.dump(a + b, open("abba/local/.runtime/demo-questions.json", "w"), indent=1)
PY
# The workflow API is a commercial-edition feature, so the workflows only exist with the (git-ignored) commercial override. With it, the Temporal workflows (the Incident brief,
# payments, vulnerabilities) run behind the app's own workflow API; tokens for that are generated once and kept in abba/local/.runtime/tokens.env.
if [ -f abba/local/commercial.override.yml ]; then
  F+=(-f abba/local/commercial.override.yml -f abba/local/docker-compose.risk-gateway.yml -f abba/local/docker-compose.judge.yml)
  [ -f abba/local/.runtime/tokens.env ] || { umask 077; printf 'ABBA_ADMIN_API_TOKEN=%s\nWORKFLOW_GATEWAY_TOKEN=%s\n' "$(openssl rand -hex 24)" "$(openssl rand -hex 24)" > abba/local/.runtime/tokens.env; }
  grep -q '^ABBA_QUERY_API_TOKEN=' abba/local/.runtime/tokens.env || { umask 077; printf 'ABBA_QUERY_API_TOKEN=%s\n' "$(openssl rand -hex 24)" >> abba/local/.runtime/tokens.env; }   # read-only (sql_reader) token the worker and the Judge read with
  grep -q '^JUDGE_TOKEN=' abba/local/.runtime/tokens.env || { umask 077; printf 'JUDGE_TOKEN=%s\n' "$(openssl rand -hex 24)" >> abba/local/.runtime/tokens.env; }   # the rules check the case page asks (judge_service.py)
  set -a; . abba/local/.runtime/tokens.env; set +a
fi
dc() { docker compose --project-directory . -p "${ABBA_PROJECT:-abba-local}" "${F[@]}" "$@"; }
case "${1:-up}" in
  down) dc down -v; exit 0;;
  workflow) export OMNIGATE_LLM_API_KEY=${OMNIGATE_LLM_API_KEY:-dummy}; dc up --build --no-deps -d worker gateway; exit 0;;
  layer) export OMNIGATE_LLM_API_KEY=${OMNIGATE_LLM_API_KEY:-dummy}; dc up --build -d thinking-layer; exit 0;;
esac
export OMNIGATE_LLM_API_KEY=${OMNIGATE_LLM_API_KEY:-dummy}
dc up --build -d
python3 "$HERE/bootstrap.py"
# A question whose SQL changed after it was first seeded is skipped by the seeder (it matches on text): replace those entries so the screens do not fail with errors such as "column s.tier does not exist".
python3 "$HERE/refresh-questions.py" --seed || true
echo
echo "ABBA  http://localhost:8097   sign in as curator / Curator-SI-1 (everything), alice / demo (starts workflows), bob and carol / demo (approve), public / Public-SI-1 (restricted)"
echo "Ask     http://localhost:8080   Admin  http://localhost:8080/admin  admin / Admin-SI-1"
[ -z "${OMNIGATE_LLM_API_KEY##dummy}" ] && echo "No model key set: approved questions work, free-form ones will not (export OMNIGATE_LLM_API_KEY=sk-ant-... and run this again)."
