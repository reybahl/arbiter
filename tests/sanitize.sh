#!/bin/sh
set -eu
tmp=$(mktemp -d /tmp/arbiter-san.XXXXXXXX)
trap 'rm -rf "$tmp"' EXIT
export TEST_ARBITER="$tmp/arbiter"
export ASAN_OPTIONS="detect_leaks=1:halt_on_error=1:abort_on_error=1:log_path=$tmp/asan"
export UBSAN_OPTIONS="halt_on_error=1:print_stacktrace=1:log_path=$tmp/ubsan"
set -- -std=c11 -Wall -Wextra -Wpedantic -Werror -O1 -g -fno-omit-frame-pointer -fsanitize=address,undefined -fno-sanitize-recover=all
"${CC:-cc}" "$@" -o "$TEST_ARBITER" arbiter.c
"${CC:-cc}" "$@" -o "$tmp/policy" tests/policy.c
status=0
python3 - "$tmp/policy" <<'PYTEST'
import subprocess, sys
try:
    subprocess.run([sys.argv[1]],check=True,timeout=10)
except subprocess.TimeoutExpired:
    sys.exit("Sanitizer runtime stalled at startup. Try make sanitize CC=/opt/homebrew/opt/llvm/bin/clang")
PYTEST
python3 tests/test.py || status=1
python3 tests/test_benchmark_metadata.py || status=1
python3 tests/release.py || status=1
python3 tests/worktrees.py || status=1
# Let short-lived test daemons exit before inspecting their sanitizer output.
sleep 2
for log in "$tmp"/asan.* "$tmp"/ubsan.*; do
    if test -s "$log"; then cat "$log"; status=1; fi
done
exit "$status"
