#!/bin/sh
# Install from this checkout. Never edit shell startup files or agent settings.
set -eu
cd "$(dirname "$0")"
if [ "$(uname -s)" != Darwin ] || ! xcrun --find clang >/dev/null 2>&1; then
    echo 'arbiter needs macOS and the Apple Command Line Tools (xcode-select --install).' >&2
    exit 1
fi
prefix=${PREFIX:-"$HOME/.local"}
case "$prefix" in /*) ;; *) echo 'PREFIX must be absolute' >&2; exit 1;; esac
make install PREFIX="$prefix"
printf 'Installed %s/bin/arbiter\n' "$prefix"
case ":${PATH:-}:" in
    *:"$prefix/bin":*) ;;
    *) printf 'Add %s/bin to your PATH.\n' "$prefix";;
esac
printf '%s\n' 'Optional agent integration: arbiter hook install'
