#!/usr/bin/env bash
# `check` in an empty package dir must fail and name the missing Markov cache, without docker or a GPU.
set -u
here=$(cd "$(dirname "$0")" && pwd)
tmp=$(mktemp -d); trap 'rm -rf "$tmp"' EXIT
out=$(env -i PATH=/usr/bin:/bin HOME="$tmp" PKG_DIR="$tmp" bash "$here/start-rank.sh" 0 check 2>&1); rc=$?
fail=0
[[ $rc -ne 0 ]] || { echo "FAIL: exit code 0 for an empty package dir"; fail=1; }
[[ $out == *markov_top_tokens.json* ]] || { echo "FAIL: output does not name markov_top_tokens.json"; fail=1; }
[[ $out == *MODEL_DIR* ]] || { echo "FAIL: output does not name the missing MODEL_DIR"; fail=1; }
# a wrong Markov cache must be named too
mkdir -p "$tmp/cache"; echo '{}' > "$tmp/cache/markov_top_tokens.json"
out=$(env -i PATH=/usr/bin:/bin HOME="$tmp" PKG_DIR="$tmp" bash "$here/start-rank.sh" 0 check 2>&1); rc=$?
[[ $rc -ne 0 && $out == *markov_top_tokens.json*SHA-256* ]] || { echo "FAIL: wrong SHA-256 of the Markov cache not reported"; fail=1; }
[[ $fail -eq 0 ]] && echo "OK: check names the missing dependencies"
exit $fail
