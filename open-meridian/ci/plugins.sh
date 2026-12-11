#!/bin/bash
# The run's three plugins, made the way a person makes them with the released
# CLI: `meridian connect` (the person allows it in a browser: connect.py), then
# `upload` (built here with docker, into the deployment's own registry) and
# `launch` of each:
#   - plugin-ecb at a pinned commit, holding `data`, as instance `ecb`: the
#     ECB's reference rates, public and keyless;
#   - plugin-us-treasury at a pinned commit, holding `data`, as instance
#     `us-treasury`: the Treasury's rates, public and keyless;
#   - this fork's plugin, holding `reporting`, as instance `workspace`, its
#     front end built first (frontend.sh).
#
# Reads: RUN_DIR, KUBECONFIG, ECB_REPO, ECB_REV, US_TREASURY_REPO, US_TREASURY_REV.
set -euo pipefail
: "${RUN_DIR:?}" "${KUBECONFIG:?}" "${ECB_REPO:?}" "${ECB_REV:?}" "${US_TREASURY_REPO:?}" "${US_TREASURY_REV:?}"
HERE="$(cd "$(dirname "$0")" && pwd)"
DASHBOARD=http://meridian.localhost

fetch() {
  git init -q "$1"
  git -C "$1" fetch -q --depth 1 "$2" "$3"
  git -C "$1" checkout -q FETCH_HEAD
}
fetch "$RUN_DIR/plugin-ecb" "$ECB_REPO" "$ECB_REV"
fetch "$RUN_DIR/plugin-us-treasury" "$US_TREASURY_REPO" "$US_TREASURY_REV"

meridian connect "$DASHBOARD" >"$RUN_DIR/connect.log" 2>&1 &
connecting=$!
python3 "$HERE/connect.py" "$RUN_DIR/connect.log" "$RUN_DIR/person.json" "$DASHBOARD"
wait "$connecting" || { echo "plugins: meridian connect failed" >&2; sed -E 's/(code|state|code_challenge)=[^&[:space:]]*/\1=…/g' "$RUN_DIR/connect.log" >&2; exit 1; }

meridian plugin upload --dir "$RUN_DIR/plugin-ecb"
meridian plugin upload --dir "$RUN_DIR/plugin-us-treasury"
meridian plugin upload --dir "$HERE/../plugin"
meridian plugin launch ecb "$(sed -n 's/^version = "\(.*\)"/\1/p' "$RUN_DIR/plugin-ecb/pyproject.toml")" --instance ecb --yes
meridian plugin launch us-treasury "$(sed -n 's/^version = "\(.*\)"/\1/p' "$RUN_DIR/plugin-us-treasury/pyproject.toml")" --instance us-treasury --yes
meridian plugin launch workspace "$(sed -n 's/^version = "\(.*\)"/\1/p' "$HERE/../plugin/pyproject.toml")" --instance workspace --yes
for instance in ecb us-treasury workspace; do
  echo "plugins: waiting for ${instance}, at most 600s"
  kubectl -n meridian wait --for=condition=Available --timeout=600s "deployment/meridian-meridian-runtime-plugin-${instance}"
done
meridian plugin list
