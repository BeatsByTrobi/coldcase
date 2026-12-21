#!/bin/sh
# Installs the `coldcase` command on Linux and macOS. Run it again to update.
#
#   COLDCASE_BIN  folder to install into (default ~/.local/bin, or
#                /usr/local/bin when run as root)
#   COLDCASE_URL  where to download from (for testing)
set -eu

fail() {
    echo "coldcase: $1" >&2
    exit 1
}

add_to_path() {
    case ":$PATH:" in *":$1:"*) return ;; esac
    case "${SHELL:-}" in
        */zsh) rc="${ZDOTDIR:-$HOME}/.zshrc" ;;
        */bash) if [ "$(uname)" = Darwin ]; then rc="$HOME/.bash_profile"; else rc="$HOME/.bashrc"; fi ;;
        */fish) rc="${XDG_CONFIG_HOME:-$HOME/.config}/fish/conf.d/coldcase.fish" ;;
        *) rc="$HOME/.profile" ;;
    esac
    case "$rc" in
        *.fish) line="set -gx PATH \"$1\" \$PATH" ;;
        *) line="export PATH=\"$1:\$PATH\"" ;;
    esac
    if ! grep -qsF "$line" "$rc"; then
        mkdir -p "$(dirname "$rc")"
        printf '\n# Added by the coldcase installer\n%s\n' "$line" >> "$rc"
        echo "Added $1 to your PATH in $rc."
    fi
    echo "Open a new terminal before you use it."
}

# Everything runs from main, so a half-downloaded script does nothing.
main() {
    url="${COLDCASE_URL:-https://github.com/BeatsByTrobi/coldcase/releases/latest/download}"
    if [ "$(id -u)" = 0 ]; then bin=/usr/local/bin; else bin="$HOME/.local/bin"; fi
    bin="${COLDCASE_BIN:-$bin}"

    command -v git >/dev/null 2>&1 || fail "git is required. Install it, then run this again."
    python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null ||
        fail "Python 3.9 or newer is required. Install python3, then run this again."

    mkdir -p "$bin"
    # Same folder as the target, so the final mv is atomic.
    tmp="$(mktemp "$bin/.coldcase.XXXXXX")"
    trap 'rm -f "$tmp"' EXIT
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL "$url/coldcase.pyz" -o "$tmp" || fail "download failed"
    else
        wget -qO "$tmp" "$url/coldcase.pyz" || fail "download failed"
    fi
    version="$(python3 "$tmp" --version)" || fail "the download is damaged; nothing was installed"
    chmod 755 "$tmp"
    mv -f "$tmp" "$bin/coldcase"

    echo "Installed $version to $bin/coldcase"
    add_to_path "$bin"
    echo "Try it inside a Python project: coldcase scan"
}

main
