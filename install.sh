#!/bin/sh
# Build locally from a checkout, or fetch a stable release through a pipe.
# Keep the entry point last so a truncated download cannot start installation.
set -eu

fail() {
    printf 'arbiter: %s\n' "$*" >&2
    exit 1
}

fetch_source() {
    archive="$work/source.tar.gz"
    ref=${ARBITER_VERSION:-latest}
    case "$ref" in
        latest) url=https://github.com/reybahl/arbiter/releases/latest/download/arbiter-source.tar.gz ;;
        main) url=https://codeload.github.com/reybahl/arbiter/tar.gz/refs/heads/main ;;
        *)
            printf '%s\n' "$ref" | grep -Eq '^v[0-9]+\.[0-9]+\.[0-9]+$' ||
                fail 'ARBITER_VERSION must be latest, main, or vMAJOR.MINOR.PATCH.'
            url="https://github.com/reybahl/arbiter/releases/download/$ref/arbiter-source.tar.gz" ;;
    esac
    printf 'Fetching reybahl/arbiter (%s)…\n' "$ref"
    if ! curl -qfsL --proto '=https' --connect-timeout 10 --max-time 90 \
        "$url" -o "$archive"; then
        command -v gh >/dev/null 2>&1 ||
            fail 'Download failed. Check that the release is published, or use an authenticated GitHub CLI or source checkout.'
        if [ "$ref" = main ]; then
            GH_PROMPT_DISABLED=1 gh api --hostname github.com repos/reybahl/arbiter/tarball/main >"$archive" ||
                fail 'Could not fetch main. Check repo access or use a source checkout.'
        elif [ "$ref" = latest ]; then
            GH_PROMPT_DISABLED=1 gh release download --repo reybahl/arbiter \
                --pattern arbiter-source.tar.gz --output "$archive" --clobber ||
                fail 'No published stable release could be downloaded. Use a source checkout for development.'
        else
            GH_PROMPT_DISABLED=1 gh release download "$ref" --repo reybahl/arbiter \
                --pattern arbiter-source.tar.gz --output "$archive" --clobber ||
                fail "Could not download $ref. Check the release and repo access."
        fi
    fi
    tar -xzf "$archive" -C "$work/src" --strip-components 1 ||
        fail 'Could not unpack the source archive.'
}

# Emit only validated agent names. Word splitting and glob settings stay
# inside this subshell, including when parsing an interactive response.
selection() (
    set -f
    IFS=' ,'
    set -- $1
    [ "$#" -gt 0 ] || exit 1
    if [ "$#" -eq 1 ]; then
        case "$1" in
            all|a|6) printf 'all'; exit 0 ;;
            none|n|0) exit 0 ;;
        esac
    fi
    chosen=
    for item do
        case "$item" in
            claude|1) agent=claude ;;
            codex|2) agent=codex ;;
            opencode|3) agent=opencode ;;
            cursor|4) agent=cursor ;;
            antigravity|5) agent=antigravity ;;
            *) exit 1 ;;
        esac
        case " $chosen " in
            *" $agent "*) ;;
            *) chosen=${chosen:+"$chosen "}$agent ;;
        esac
    done
    printf '%s' "$chosen"
)

main() {
    hooks=
    case ${1:-} in
        -h|--help)
            printf '%s\n' 'Usage: ./install.sh [--hooks claude,codex,opencode,cursor,antigravity|all | --no-hooks]' \
                'Choose agents interactively, or pass a comma-separated list.' \
                'Without a terminal the default is binary only.' \
                'Pipe installs use the latest stable release. Set ARBITER_VERSION to pin vX.Y.Z or opt into main.' \
                'Set PREFIX to change the install directory (default $HOME/.local).'
            return ;;
        --hooks)
            shift
            hooks=$(selection "$*") || fail 'Use --hooks claude,codex,opencode,cursor,antigravity, a subset, or all.' ;;
        --no-hooks) [ "$#" -eq 1 ] || fail 'Too many arguments. Try --help.' ;;
        '') [ "$#" -eq 0 ] || fail 'Empty argument. Try --help.' ;;
        *) fail "Unknown option: $1. Try --help." ;;
    esac
    prefix=${PREFIX:-"$HOME/.local"}
    case "$prefix" in /*) ;; *) fail 'PREFIX must be an absolute path.' ;; esac
    [ "$(uname -s)" = Darwin ] || fail 'macOS is required.'
    xcode-select -p >/dev/null 2>&1 && xcrun --find clang >/dev/null 2>&1 ||
        fail 'Install Apple Command Line Tools with xcode-select --install.'
    bin="$prefix/bin/arbiter"
    [ ! -d "$bin" ] && [ ! -L "$bin" ] || fail "Refusing to replace a directory or symlink at $bin."

    unset CDPATH MAKEFLAGS MFLAGS MAKEFILES GNUMAKEFLAGS
    work=$(mktemp -d "${TMPDIR:-/tmp}/arbiter-install.XXXXXXXX")
    trap 'rm -r "$work"' EXIT
    trap 'exit 1' HUP INT TERM
    mkdir "$work/src"
    # Never use a Makefile from the caller's working directory in pipe mode.
    case "$0" in
        */install.sh|install.sh)
            src=$(cd "$(dirname "$0")" && pwd -P)
            if [ -f "$src/arbiter.c" ] && [ -f "$src/Makefile" ]; then
                cp "$src/Makefile" "$src/arbiter.c" "$src/"*.h "$work/src/"
            else
                fetch_source
            fi ;;
        *) fetch_source ;;
    esac

    make -s -C "$work/src" arbiter </dev/null
    version=$("$work/src/arbiter" --version)
    case ${ref:-} in
        v*) [ "$version" = "arbiter ${ref#v}" ] || fail 'Downloaded source does not match the requested version.' ;;
    esac
    # stdin may still contain the installer. The compiled picker talks to
    # the controlling terminal, returning only selected agent names on stdout.
    if [ "$#" -eq 0 ] && [ -t 1 ] && ( : </dev/tty ) 2>/dev/null; then
        hooks=$("$work/src/arbiter" hook pick "$bin" </dev/tty 2>/dev/tty)
        [ "$hooks" != cancel ] || return 0
    fi
    mkdir -p "$prefix/bin"
    install -S -m 755 "$work/src/arbiter" "$bin"
    printf 'Installed %s at %s\n' "$version" "$bin"

    if [ -n "$hooks" ]; then
        if [ "$hooks" = all ]; then
            "$bin" hook install </dev/null
        else
            # Preflight all selections before applying any of them.
            for agent in $hooks; do "$bin" hook status "$agent" >/dev/null; done
            for agent in $hooks; do "$bin" hook install "$agent"; done
        fi
        printf '%s\n' 'Restart the selected agents to load the hooks.'
    else
        printf 'Agent settings unchanged. To add hooks later, run arbiter hook install.\n'
    fi
    case ":${PATH:-}:" in
        *:"$prefix/bin":*) ;;
        *) printf 'Add %s/bin to your PATH to run arbiter by name.\n' "$prefix" ;;
    esac
}

main "$@"
